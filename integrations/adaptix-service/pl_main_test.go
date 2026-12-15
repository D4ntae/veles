package main

import (
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"

	adaptix "github.com/Adaptix-Framework/axc2"
)

const testSchema = `{
  "version": 1,
  "plugins": [
    {"id": "delivery.resource", "name": "Resource", "description": "", "category": "delivery", "fieldKeys": []},
    {"id": "pipeline.png", "name": "PNG stage", "description": "", "category": "pipeline", "fieldKeys": []}
  ],
  "fields": [
    {"key": "build.mode", "tomlPath": "build.mode", "owner": "core", "label": "Mode", "type": "string", "description": "", "required": false, "secret": false, "minimum": null, "maximum": null, "choices": [{"value": "release", "label": "Release"}, {"value": "debug", "label": "Debug"}]},
    {"key": "payload.path", "tomlPath": "payload.path", "owner": "delivery.resource", "label": "Payload file", "type": "path", "description": "", "required": true, "secret": false, "minimum": null, "maximum": null, "choices": null, "format": "payload-upload", "fileOptionsEndpoint": "/api/v1/payloads"},
    {"key": "pipeline.png.image", "tomlPath": "pipeline.png.image", "owner": "pipeline.png", "label": "PNG image", "type": "path", "description": "", "required": true, "secret": false, "minimum": null, "maximum": null, "choices": null, "format": "file-upload", "accept": ".png"}
  ],
  "categories": [
    {"id": "build", "label": "Build", "title": "Build", "description": "Build options", "selection": "none", "default": null, "order": 10, "configPath": null},
    {"id": "delivery", "label": "Delivery", "title": "Delivery", "description": "", "selection": "single", "default": "resource", "order": 20, "configPath": "plugins.delivery"},
    {"id": "pipeline", "label": "Pipeline", "title": "Pipeline", "description": "", "selection": "ordered", "default": [], "order": 30, "configPath": "plugins.pipeline"}
  ],
  "constraints": [],
  "initialConfiguration": {"plugins": {"delivery": "resource", "pipeline": []}, "build": {"mode": "release"}},
  "llvmPasses": []
}`

/// fake teamserver

type fakeTeamserver struct {
	mu      sync.Mutex
	pushes  []string
	storage map[string][]byte
}

func (f *fakeTeamserver) TsServiceSendDataAll(service string, data string) {}
func (f *fakeTeamserver) TsServiceSendDataClient(operator string, service string, data string) {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.pushes = append(f.pushes, data)
}
func (f *fakeTeamserver) TsExtenderDataSave(name string, key string, value []byte) error {
	f.mu.Lock()
	defer f.mu.Unlock()
	f.storage[name+":"+key] = append([]byte(nil), value...)
	return nil
}
func (f *fakeTeamserver) TsExtenderDataLoad(name string, key string) ([]byte, error) {
	f.mu.Lock()
	defer f.mu.Unlock()
	value, ok := f.storage[name+":"+key]
	if !ok {
		return nil, fmt.Errorf("not found")
	}
	return append([]byte(nil), value...), nil
}

func (f *fakeTeamserver) waitPushOfType(t *testing.T, typ string) map[string]any {
	t.Helper()
	return f.waitPushOfTypeAfter(t, typ, 0)
}

// waitPushOfTypeAfter waits for a push of the given type at index >= after,
// so assertions do not match stale pushes from earlier calls.
func (f *fakeTeamserver) waitPushOfTypeAfter(t *testing.T, typ string, after int) map[string]any {
	t.Helper()
	deadline := time.Now().Add(6 * time.Second)
	for {
		if push := f.pushOfTypeAfter(typ, after); push != nil {
			return push
		}
		if time.Now().After(deadline) {
			t.Fatalf("no push of type %q arrived after index %d (have %d pushes)", typ, after, f.pushCount())
		}
		time.Sleep(10 * time.Millisecond)
	}
}

func (f *fakeTeamserver) pushOfType(typ string) map[string]any {
	return f.pushOfTypeAfter(typ, 0)
}

func (f *fakeTeamserver) pushOfTypeAfter(typ string, after int) map[string]any {
	pushes := f.pushesOfType(typ)
	var found map[string]any
	for _, indexed := range pushes {
		if indexed.index >= after {
			found = indexed.push
		}
	}
	return found
}

type indexedPush struct {
	index int
	push  map[string]any
}

func (f *fakeTeamserver) pushesOfType(typ string) []indexedPush {
	f.mu.Lock()
	defer f.mu.Unlock()
	var found []indexedPush
	for index, raw := range f.pushes {
		var candidate map[string]any
		if json.Unmarshal([]byte(raw), &candidate) == nil && candidate["type"] == typ {
			found = append(found, indexedPush{index: index, push: candidate})
		}
	}
	return found
}

func (f *fakeTeamserver) pushCount() int {
	f.mu.Lock()
	defer f.mu.Unlock()
	return len(f.pushes)
}

/// mock Veles Deployment API

type buildSubmission struct {
	Configuration     map[string]any
	AttachmentFields  []string
	AttachmentContent []byte
	PayloadContent    []byte
	PayloadReference  string
}

type velesAPIMock struct {
	t            *testing.T
	server       *httptest.Server
	submits      chan buildSubmission
	finalStatus  string // reported after pollsToFinal status polls
	pollsToFinal int32
	pollCount    int32
	slowDownload time.Duration // stalls the artifact body before writing
}

func newVelesAPIMock(t *testing.T) *velesAPIMock {
	m := &velesAPIMock{
		t:            t,
		submits:      make(chan buildSubmission, 8),
		finalStatus:  "succeeded",
		pollsToFinal: 2,
	}
	m.server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/v1/auth/login"):
			body, _ := io.ReadAll(r.Body)
			var creds struct {
				Username string `json:"username"`
				Password string `json:"password"`
			}
			_ = json.Unmarshal(body, &creds)
			if creds.Username != "operator" || creds.Password != "secret" {
				w.Header().Set("Content-Type", "application/json")
				w.WriteHeader(http.StatusUnauthorized)
				_, _ = w.Write([]byte(`{"detail": "invalid username or password"}`))
				return
			}
			w.Header().Set("Content-Type", "application/json")
			_, _ = w.Write([]byte(`{"access_token": "test-token", "token_type": "bearer", "expires_at": "2030-01-01T00:00:00Z"}`))

		case r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/api/v1/schema"):
			m.requireToken(w, r)
			_, _ = w.Write([]byte(testSchema))

		case r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/api/v1/payloads"):
			m.requireToken(w, r)
			_, _ = w.Write([]byte(`{"files": [{"value": "standard.bin", "label": "Standard payload", "url": "/api/v1/payloads/standard.bin", "size": 16}]}`))

		case r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/api/v1/presets"):
			m.requireToken(w, r)
			_, _ = w.Write([]byte(`{"presets": ["release-exe"]}`))

		case r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/api/v1/presets/release-exe"):
			m.requireToken(w, r)
			_, _ = w.Write([]byte(`{"name": "release-exe", "configuration": {"plugins": {"delivery": "resource"}, "build": {"mode": "debug"}}, "default_manifest_toml": null}`))

		case r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/api/v1/artifacts"):
			m.requireToken(w, r)
			if err := r.ParseMultipartForm(16 << 20); err != nil {
				http.Error(w, "bad multipart: "+err.Error(), http.StatusBadRequest)
				return
			}
			submission := buildSubmission{}
			if configuration := r.FormValue("configuration"); configuration != "" {
				if err := json.Unmarshal([]byte(configuration), &submission.Configuration); err != nil {
					http.Error(w, "configuration is not valid JSON", http.StatusBadRequest)
					return
				}
			} else {
				http.Error(w, "supply exactly one of configuration, profile, or preset", http.StatusBadRequest)
				return
			}
			submission.PayloadReference = r.FormValue("payload_reference")
			if fields := r.FormValue("attachment_fields"); fields != "" {
				_ = json.Unmarshal([]byte(fields), &submission.AttachmentFields)
			}
			if file, _, err := r.FormFile("payload"); err == nil {
				content, _ := io.ReadAll(file)
				submission.PayloadContent = content
				_ = file.Close()
			}
			if files := r.MultipartForm.File["attachments"]; len(files) > 0 {
				if opened, err := files[0].Open(); err == nil {
					content, _ := io.ReadAll(opened)
					submission.AttachmentContent = content
					_ = opened.Close()
				}
			}
			m.submits <- submission
			w.WriteHeader(http.StatusAccepted)
			_, _ = w.Write([]byte(`{"id": "b-1234", "status": "queued", "message": "", "status_url": "/api/v1/artifacts/b-1234/status"}`))

		case r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/status"):
			m.requireToken(w, r)
			count := atomic.AddInt32(&m.pollCount, 1)
			status := "building"
			if count >= m.pollsToFinal {
				status = m.finalStatus
			}
			_, _ = w.Write([]byte(fmt.Sprintf(`{"id": "b-1234", "status": %q, "message": ""}`, status)))

		case r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/log"):
			m.requireToken(w, r)
			_, _ = w.Write([]byte("compiling...\nlinking...\nfailed: boom\n"))

		case r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/download"):
			m.requireToken(w, r)
			if m.slowDownload > 0 {
				time.Sleep(m.slowDownload) // stall past the client timeout mid-request
			}
			w.Header().Set("Content-Disposition", `attachment; filename="veles-artifact.exe"`)
			_, _ = w.Write([]byte("BINARY-ARTIFACT-CONTENT"))

		default:
			w.WriteHeader(http.StatusNotFound)
		}
	}))
	t.Cleanup(m.server.Close)
	return m
}

func (m *velesAPIMock) requireToken(w http.ResponseWriter, r *http.Request) {
	if r.Header.Get("Authorization") != "Bearer test-token" {
		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusUnauthorized)
		_, _ = w.Write([]byte(`{"detail": "authentication required"}`))
	}
}

func (m *velesAPIMock) url() string { return m.server.URL }

/// helpers

func newService(t *testing.T, apiURL string) (*PluginService, *fakeTeamserver) {
	t.Helper()
	fake := &fakeTeamserver{storage: make(map[string][]byte)}
	service, ok := InitPlugin(fake, "", apiURL).(adaptix.PluginService)
	if !ok || service == nil {
		t.Fatal("InitPlugin did not return a service")
	}
	return service.(*PluginService), fake
}

func configureOperator(t *testing.T, service *PluginService, apiURL, operator string) {
	t.Helper()
	args, _ := json.Marshal(storedConfig{URL: apiURL, Username: "operator", Password: "secret"})
	service.Call(operator, "configure", string(args))
	push := service.ts.(*fakeTeamserver).waitPushOfType(t, "configure_result")
	if push["ok"] != true {
		t.Fatalf("configure failed: %v", push)
	}
}

/// tests

func TestNormalizeURL(t *testing.T) {
	tests := []struct {
		input   string
		want    string
		wantErr bool
	}{
		{input: "10.0.0.5", want: "http://10.0.0.5:8000"},
		{input: "10.0.0.5:9000", want: "http://10.0.0.5:9000"},
		{input: "http://127.0.0.1:8000/", want: "http://127.0.0.1:8000"},
		{input: "https://veles.internal", want: "https://veles.internal"},
		{input: "", want: ""},
		{input: "ftp://veles.internal", wantErr: true},
		{input: "http://veles.internal?bad=true", wantErr: true},
	}
	for _, test := range tests {
		got, err := normalizeURL(test.input)
		if (err != nil) != test.wantErr {
			t.Errorf("normalizeURL(%q) error = %v, wantErr %v", test.input, err, test.wantErr)
		}
		if !test.wantErr && got != test.want {
			t.Errorf("normalizeURL(%q) = %q, want %q", test.input, got, test.want)
		}
	}
}

func TestContentDispositionName(t *testing.T) {
	cases := map[string]string{
		`attachment; filename="artifact.exe"`:         "artifact.exe",
		`attachment; filename="/etc/passwd"`:          "passwd",
		`attachment; filename*=UTF-8''payload%20.bin`: "payload%20.bin",
		"": "",
	}
	for header, want := range cases {
		if got := contentDispositionName(header); got != want {
			t.Errorf("contentDispositionName(%q) = %q, want %q", header, got, want)
		}
	}
}

func TestGenerateWithoutConfiguration(t *testing.T) {
	m := newVelesAPIMock(t)
	service, fake := newService(t, m.url())
	before := fake.pushCount()

	service.Call("alice", "generate", "")

	push := fake.waitPushOfType(t, "error")
	if !strings.Contains(push["message"].(string), "not configured") {
		t.Fatalf("expected not-configured error, got: %v", push)
	}
	if fake.pushCount() != before+1 {
		t.Fatalf("expected exactly one push, got %d", fake.pushCount()-before)
	}
}

func TestGenerateIncludesSchemaAndPresets(t *testing.T) {
	m := newVelesAPIMock(t)
	service, fake := newService(t, m.url())
	configureOperator(t, service, m.url(), "alice")

	service.Call("alice", "generate", "")
	push := fake.waitPushOfType(t, "schema")

	schema, ok := push["schema"].(map[string]any)
	if !ok || schema["version"].(float64) != 1 {
		t.Fatalf("schema missing or wrong version: %v", push)
	}
	presets, ok := push["presets"].([]any)
	if !ok || len(presets) != 1 {
		t.Fatalf("presets missing: %v", push)
	}
	preset := presets[0].(map[string]any)
	if preset["name"] != "release-exe" {
		t.Fatalf("unexpected preset: %v", preset)
	}
	presetConfig, ok := preset["configuration"].(map[string]any)
	if !ok || presetConfig["build"] == nil {
		t.Fatalf("preset configuration missing: %v", preset)
	}
	fileOptions, ok := push["file_options"].(map[string]any)
	if !ok {
		t.Fatalf("standard file options missing: %v", push)
	}
	payloads, ok := fileOptions["/api/v1/payloads"].([]any)
	if !ok || len(payloads) != 1 || payloads[0].(map[string]any)["value"] != "standard.bin" {
		t.Fatalf("unexpected standard payload options: %v", fileOptions)
	}
}

func TestBuildWithStandardPayloadReference(t *testing.T) {
	m := newVelesAPIMock(t)
	service, fake := newService(t, m.url())
	configureOperator(t, service, m.url(), "alice")

	args, _ := json.Marshal(buildRequest{
		Configuration:    map[string]any{"plugins": map[string]any{"delivery": "resource"}},
		PayloadReference: "standard.bin",
	})
	service.Call("alice", "build", string(args))
	fake.waitPushOfType(t, "build_submitted")

	select {
	case submission := <-m.submits:
		if submission.PayloadReference != "standard.bin" {
			t.Fatalf("payload_reference wrong: %q", submission.PayloadReference)
		}
		if len(submission.PayloadContent) != 0 {
			t.Fatalf("unexpected uploaded payload: %q", submission.PayloadContent)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("the plugin never submitted the build")
	}
}

func TestBuildSubmitPollAndDownload(t *testing.T) {
	m := newVelesAPIMock(t)
	service, fake := newService(t, m.url())
	configureOperator(t, service, m.url(), "alice")

	payloadBase64 := base64.StdEncoding.EncodeToString([]byte("PAYLOAD-BYTES"))
	attachmentBase64 := base64.StdEncoding.EncodeToString([]byte("PNG-IMAGE-BYTES"))
	args, _ := json.Marshal(buildRequest{
		Configuration: map[string]any{
			"plugins":  map[string]any{"delivery": "resource"},
			"build":    map[string]any{"mode": "release"},
			"pipeline": map[string]any{"stages": []string{"png"}},
		},
		Payload:     &fileUpload{Name: "payload.bin", Base64: payloadBase64},
		Attachments: []fileUpload{{Path: "pipeline.png.image", Name: "pipeline_png_image.png", Base64: attachmentBase64}},
	})
	service.Call("alice", "build", string(args))

	// 1. submission accepted
	submitted := fake.waitPushOfType(t, "build_submitted")
	artifact := submitted["artifact"].(map[string]any)
	if artifact["id"] != "b-1234" {
		t.Fatalf("unexpected build id: %v", artifact)
	}

	// 2. the multipart request carried the right parts
	select {
	case submission := <-m.submits:
		if submission.Configuration["plugins"] == nil {
			t.Fatalf("configuration form field missing: %v", submission.Configuration)
		}
		if string(submission.PayloadContent) != "PAYLOAD-BYTES" {
			t.Fatalf("payload part wrong: %q", submission.PayloadContent)
		}
		if string(submission.AttachmentContent) != "PNG-IMAGE-BYTES" {
			t.Fatalf("attachment part wrong: %q", submission.AttachmentContent)
		}
		if len(submission.AttachmentFields) != 1 || submission.AttachmentFields[0] != "pipeline.png.image" {
			t.Fatalf("attachment_fields wrong: %v", submission.AttachmentFields)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("the plugin never submitted the build")
	}

	// 3. the artifact is delivered with base64 content
	delivered := fake.waitPushOfType(t, "artifact")
	if delivered["filename"] != "veles-artifact.exe" {
		t.Fatalf("unexpected filename: %v", delivered["filename"])
	}
	decoded, err := base64.StdEncoding.DecodeString(delivered["base64"].(string))
	if err != nil || string(decoded) != "BINARY-ARTIFACT-CONTENT" {
		t.Fatalf("artifact content wrong: %q %v", decoded, err)
	}

	downloadStatuses := fake.pushesOfType("artifact_download_status")
	if len(downloadStatuses) < 2 ||
		downloadStatuses[0].push["status"] != "downloading" ||
		downloadStatuses[len(downloadStatuses)-1].push["status"] != "downloaded" {
		t.Fatalf("download lifecycle missing or out of order: %v", downloadStatuses)
	}
}

func TestBuildFailureDeliversStatusAndLog(t *testing.T) {
	m := newVelesAPIMock(t)
	m.finalStatus = "failed"
	service, fake := newService(t, m.url())
	configureOperator(t, service, m.url(), "alice")

	args, _ := json.Marshal(buildRequest{Configuration: map[string]any{"build": map[string]any{"mode": "release"}}})
	service.Call("alice", "build", string(args))

	fake.waitPushOfType(t, "build_submitted")
	// the failed status is the terminal push; wait for the log tail which is
	// only fetched after the terminal state, then verify the last status push
	fake.waitPushOfType(t, "build_log")
	status := fake.waitPushOfType(t, "build_status")
	if status["artifact"].(map[string]any)["status"] != "failed" {
		t.Fatalf("expected failed status, got: %v", status)
	}
	logPush := fake.waitPushOfType(t, "build_log")
	if !strings.Contains(logPush["log"].(string), "failed: boom") {
		t.Fatalf("log tail missing: %v", logPush)
	}
	// no artifact push may arrive for a failed build
	if push := fake.pushOfType("artifact"); push != nil {
		t.Fatalf("artifact pushed despite failure: %v", push)
	}
}

func TestBuildRejectsInvalidPayload(t *testing.T) {
	m := newVelesAPIMock(t)
	service, fake := newService(t, m.url())
	configureOperator(t, service, m.url(), "alice")

	service.Call("alice", "build", `{not json`)
	push := fake.waitPushOfTypeAfter(t, "error", 0)
	if !strings.Contains(push["message"].(string), "invalid build payload") {
		t.Fatalf("unexpected error: %v", push)
	}

	before := fake.pushCount()
	service.Call("alice", "build", `{"payload": null}`)
	push = fake.waitPushOfTypeAfter(t, "error", before)
	if !strings.Contains(push["message"].(string), "missing the configuration") {
		t.Fatalf("unexpected error: %v", push)
	}
}

// TestArtifactDownloadTimeoutSurfacesHelpfulError reproduces the reported
// "context deadline exceeded" failure: a slow artifact body must produce a
// friendly error push (with a pointer to the Veles UI) instead of a lost build.
func TestArtifactDownloadTimeoutSurfacesHelpfulError(t *testing.T) {
	m := newVelesAPIMock(t)
	m.slowDownload = 500 * time.Millisecond

	originalTimeout := downloadTimeout
	downloadTimeout = 100 * time.Millisecond
	t.Cleanup(func() { downloadTimeout = originalTimeout })

	service, fake := newService(t, m.url())
	configureOperator(t, service, m.url(), "alice")

	args, _ := json.Marshal(buildRequest{Configuration: map[string]any{"build": map[string]any{"mode": "release"}}})
	service.Call("alice", "build", string(args))

	fake.waitPushOfType(t, "build_submitted")
	fake.waitPushOfType(t, "build_status")

	deadline := time.Now().Add(15 * time.Second)
	for {
		if push := fake.pushOfType("error"); push != nil {
			if !strings.Contains(strings.ToLower(push["message"].(string)), "artifact download failed") {
				t.Fatalf("unexpected error push: %v", push)
			}
			if !strings.Contains(push["message"].(string), "Veles UI") {
				t.Fatalf("error push lacks the fallback hint: %v", push)
			}
			statuses := fake.pushesOfType("artifact_download_status")
			if len(statuses) < 3 ||
				statuses[0].push["status"] != "downloading" ||
				statuses[len(statuses)-1].push["status"] != "download failed" {
				t.Fatalf("timeout download lifecycle missing: %v", statuses)
			}
			return
		}
		if time.Now().After(deadline) {
			t.Fatal("no download error push arrived")
		}
		time.Sleep(50 * time.Millisecond)
	}
}

func TestUnknownCommand(t *testing.T) {
	m := newVelesAPIMock(t)
	service, fake := newService(t, m.url())
	service.Call("alice", "bogus", "")
	push := fake.waitPushOfType(t, "error")
	if !strings.Contains(push["message"].(string), "unknown service command") {
		t.Fatalf("expected unknown-command error, got: %v", push)
	}
}
