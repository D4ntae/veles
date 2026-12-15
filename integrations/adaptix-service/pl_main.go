// veles is an AdaptixC2 service extender that bridges the operator UI to a
// Veles Deployment API (FastAPI build service).
//
// The operator-facing .axs script (veles_service.axs) runs inside the Adaptix
// client, which has no network access. It calls this service through
// ax.service_command("veles", <function>, <args>) and receives results as JSON
// pushed back over the teamserver sync channel (the script's data_handler).
//
// Functions:
//
//	get_config  - return the per-operator saved configuration (url, username)
//	configure   - save url/username/password per operator and verify the login
//	generate    - log in, fetch GET /api/v1/schema and every preset
//	             (GET /api/v1/presets, GET /api/v1/presets/{name})
//	build       - submit POST /api/v1/artifacts (configuration + payload +
//	             attachments as multipart), poll the build status and push the
//	             finished artifact back to the operator
package main

import (
	"bytes"
	"encoding/base64"
	"encoding/json"
	"fmt"
	"io"
	"mime"
	"mime/multipart"
	"net"
	"net/http"
	"net/textproto"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strings"
	"sync"
	"time"

	adaptix "github.com/Adaptix-Framework/axc2"
)

const ServiceName = "veles"

const (
	pollInterval   = 2 * time.Second
	pollTimeout    = 30 * time.Minute
	maxDownload    = 64 << 20 // 64 MiB artifact size cap for the sync push
	maxLogTailSent = 4000
)

// downloadTimeout covers reading large artifact bodies; overridable in tests.
var downloadTimeout = 10 * time.Minute

// Duck-typed teamserver handle. The concrete *server.Teamserver satisfies this,
// so the plugin gets storage, sync push and nothing else it should not touch.
type Teamserver interface {
	TsServiceSendDataAll(service string, data string)
	TsServiceSendDataClient(operator string, service string, data string)
	TsExtenderDataSave(extenderName string, key string, value []byte) error
	TsExtenderDataLoad(extenderName string, key string) ([]byte, error)
}

type storedConfig struct {
	URL      string `json:"url"`
	Username string `json:"username"`
	Password string `json:"password"`
}

type cachedToken struct {
	token     string
	expiresAt time.Time
}

// fileUpload is one file picked by the operator in the client dialog.
// Base64 carries the file content from the client (which can read local files)
// to this plugin (which performs the actual multipart upload).
type fileUpload struct {
	Path   string `json:"path"` // configuration field path (attachments only)
	Name   string `json:"name"`
	Base64 string `json:"base64"`
}

type buildRequest struct {
	Configuration    map[string]any `json:"configuration"`
	Payload          *fileUpload    `json:"payload,omitempty"`
	PayloadReference string         `json:"payload_reference,omitempty"`
	Attachments      []fileUpload   `json:"attachments,omitempty"`
}

type PluginService struct {
	ts         Teamserver
	defaultURL string

	mu     sync.Mutex
	tokens map[string]cachedToken
}

var httpClient = &http.Client{Timeout: 20 * time.Second}

// longClient is used for large response bodies (artifact downloads, build
// logs) which can legitimately take minutes on slow links.
func longHTTPClient() *http.Client { return &http.Client{Timeout: downloadTimeout} }

func InitPlugin(ts any, moduleDir string, serviceConfig string) adaptix.PluginService {
	teamserver, ok := ts.(Teamserver)
	if !ok {
		fmt.Printf("[%s] fatal: teamserver handle has an unexpected type\n", ServiceName)
		return nil
	}

	defaultURL, err := normalizeURL(strings.TrimSpace(serviceConfig))
	if err != nil {
		fmt.Printf("[%s] ignoring invalid service_config URL: %v\n", ServiceName, err)
	}
	if defaultURL == "" {
		defaultURL, _ = normalizeURL(strings.TrimSpace(os.Getenv("VELES_API_URL")))
	}

	fmt.Printf("[%s] service initialized (default API: %q)\n", ServiceName, defaultURL)
	return &PluginService{
		ts:         teamserver,
		defaultURL: defaultURL,
		tokens:     make(map[string]cachedToken),
	}
}

// Call runs async because PluginService has no return channel; every outcome
// is pushed back to the calling operator through TsServiceSendDataClient.
func (p *PluginService) Call(operator string, function string, args string) {
	go p.dispatch(operator, function, args)
}

func (p *PluginService) dispatch(operator, function, args string) {
	defer func() {
		if r := recover(); r != nil {
			p.sendClientMsg(operator, "error", fmt.Sprintf("internal error: %v", r))
		}
	}()

	switch function {
	case "get_config":
		p.handleGetConfig(operator)

	case "configure":
		p.handleConfigure(operator, args)

	case "generate":
		p.handleGenerate(operator)

	case "build":
		p.handleBuild(operator, args)

	default:
		p.sendClientMsg(operator, "error", "unknown service command: "+function)
	}
}

/// storage

func (p *PluginService) loadConfig(operator string) (storedConfig, bool) {
	cfg := storedConfig{URL: p.defaultURL}
	data, err := p.ts.TsExtenderDataLoad(ServiceName, "config:"+operator)
	if err != nil || len(data) == 0 {
		return cfg, false
	}
	var saved storedConfig
	if json.Unmarshal(data, &saved) != nil {
		return cfg, false
	}
	if saved.URL != "" {
		cfg.URL = saved.URL
	}
	cfg.Username = saved.Username
	cfg.Password = saved.Password
	return cfg, cfg.Username != "" && cfg.Password != ""
}

func (p *PluginService) saveConfig(operator string, cfg storedConfig) error {
	data, err := json.Marshal(cfg)
	if err != nil {
		return err
	}
	if err := p.ts.TsExtenderDataSave(ServiceName, "config:"+operator, data); err != nil {
		return err
	}
	stored, err := p.ts.TsExtenderDataLoad(ServiceName, "config:"+operator)
	if err != nil || !bytes.Equal(stored, data) {
		return fmt.Errorf("saved configuration failed read-back verification")
	}
	return nil
}

/// handlers

func (p *PluginService) handleGetConfig(operator string) {
	cfg, _ := p.loadConfig(operator)
	p.send(operator, map[string]any{
		"type":     "config",
		"url":      cfg.URL,
		"username": cfg.Username,
	})
}

func (p *PluginService) handleConfigure(operator string, args string) {
	var input storedConfig
	if err := json.Unmarshal([]byte(args), &input); err != nil {
		p.sendClientMsg(operator, "error", "invalid configuration payload: "+err.Error())
		return
	}

	normalized, err := normalizeURL(input.URL)
	if err != nil {
		p.sendClientMsg(operator, "error", err.Error())
		return
	}
	input.URL = normalized
	if input.Username == "" || input.Password == "" {
		p.sendClientMsg(operator, "error", "username and password are required")
		return
	}

	if err := p.saveConfig(operator, input); err != nil {
		p.sendClientMsg(operator, "error", "configuration could not be saved: "+err.Error())
		return
	}
	p.mu.Lock()
	delete(p.tokens, operator)
	p.mu.Unlock()

	if _, err := p.login(input.URL, input.Username, input.Password); err != nil {
		p.send(operator, map[string]any{
			"type":    "configure_result",
			"ok":      false,
			"message": "Configuration saved, but the Veles server did not accept it: " + err.Error(),
		})
		return
	}

	fmt.Printf("[%s] configured by %s (API: %s, user: %s)\n", ServiceName, operator, input.URL, input.Username)
	p.send(operator, map[string]any{
		"type":    "configure_result",
		"ok":      true,
		"message": "Configuration saved and Veles server login verified (" + input.URL + ")",
	})
}

// handleGenerate fetches the schema document and every preset (including each
// preset's configuration) in one round so the client dialog can offer preset
// selection synchronously while it is open (no async pushes into a modal).
func (p *PluginService) handleGenerate(operator string) {
	cfg, configured := p.loadConfig(operator)
	if !configured {
		p.sendClientMsg(operator, "error",
			"Veles is not configured yet. Use Veles -> Config to set the server URL, username and password.")
		return
	}

	token, err := p.tokenFor(operator, cfg)
	if err != nil {
		p.sendClientMsg(operator, "error", "Veles login failed: "+err.Error())
		return
	}

	schema, err := p.fetchJSON(cfg.URL, token, "/api/v1/schema", 4<<20)
	if err != nil {
		p.forgetToken(operator)
		p.sendClientMsg(operator, "error", "could not fetch the configuration schema: "+err.Error())
		return
	}

	var envelope struct {
		Version int `json:"version"`
	}
	if err := json.Unmarshal(schema, &envelope); err != nil {
		p.sendClientMsg(operator, "error", "invalid schema response: "+err.Error())
		return
	}
	if envelope.Version != 1 {
		p.sendClientMsg(operator, "error",
			fmt.Sprintf("unsupported configuration schema version %d (expected 1)", envelope.Version))
		return
	}

	fileOptions, err := p.fetchFileOptions(cfg.URL, token, schema)
	if err != nil {
		fmt.Printf("[%s] standard files could not be loaded for %s: %v\n", ServiceName, operator, err)
		fileOptions = map[string]any{}
	}

	presets, err := p.fetchPresets(cfg.URL, token)
	if err != nil {
		// presets are optional; the dialog works without them
		fmt.Printf("[%s] presets could not be loaded for %s: %v\n", ServiceName, operator, err)
		presets = []map[string]any{}
	}

	p.send(operator, map[string]any{
		"type":         "schema",
		"url":          cfg.URL,
		"schema":       json.RawMessage(schema),
		"presets":      presets,
		"file_options": fileOptions,
	})
}

func (p *PluginService) handleBuild(operator string, args string) {
	cfg, configured := p.loadConfig(operator)
	if !configured {
		p.sendClientMsg(operator, "error",
			"Veles is not configured yet. Use Veles -> Config to set the server URL, username and password.")
		return
	}

	var request buildRequest
	if err := json.Unmarshal([]byte(args), &request); err != nil {
		p.sendClientMsg(operator, "error", "invalid build payload: "+err.Error())
		return
	}
	if request.Configuration == nil {
		p.sendClientMsg(operator, "error", "the build payload is missing the configuration object")
		return
	}

	token, err := p.tokenFor(operator, cfg)
	if err != nil {
		p.sendClientMsg(operator, "error", "Veles login failed: "+err.Error())
		return
	}

	summary, err := p.submitArtifact(cfg.URL, token, request)
	if err != nil {
		p.sendClientMsg(operator, "error", "build request rejected: "+err.Error())
		return
	}

	fmt.Printf("[%s] build %v submitted by %s (API: %s)\n", ServiceName, summary["id"], operator, cfg.URL)
	p.send(operator, map[string]any{
		"type":     "build_submitted",
		"artifact": summary,
	})

	go p.pollAndDeliver(operator, cfg, fmt.Sprintf("%v", summary["id"]))
}

/// Veles Deployment API client

func (p *PluginService) tokenFor(operator string, cfg storedConfig) (string, error) {
	p.mu.Lock()
	cached, ok := p.tokens[operator]
	p.mu.Unlock()
	if ok && time.Now().Add(2*time.Minute).Before(cached.expiresAt) {
		return cached.token, nil
	}

	token, expiresAt, err := p.loginWithExpiry(cfg.URL, cfg.Username, cfg.Password)
	if err != nil {
		return "", err
	}

	p.mu.Lock()
	p.tokens[operator] = cachedToken{token: token, expiresAt: expiresAt}
	p.mu.Unlock()
	return token, nil
}

func (p *PluginService) forgetToken(operator string) {
	p.mu.Lock()
	delete(p.tokens, operator)
	p.mu.Unlock()
}

func (p *PluginService) login(baseURL, username, password string) (string, error) {
	token, _, err := p.loginWithExpiry(baseURL, username, password)
	return token, err
}

func (p *PluginService) loginWithExpiry(baseURL, username, password string) (string, time.Time, error) {
	body, _ := json.Marshal(map[string]string{"username": username, "password": password})
	resp, err := httpClient.Post(baseURL+"/api/v1/auth/login", "application/json", bytes.NewReader(body))
	if err != nil {
		return "", time.Time{}, err
	}
	defer resp.Body.Close()

	data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode != http.StatusOK {
		return "", time.Time{}, fmt.Errorf("HTTP %s: %s", resp.Status, apiError(data))
	}

	var out struct {
		AccessToken string `json:"access_token"`
		ExpiresAt   string `json:"expires_at"`
	}
	if err := json.Unmarshal(data, &out); err != nil || out.AccessToken == "" {
		return "", time.Time{}, fmt.Errorf("login response did not contain a token")
	}
	expiresAt := time.Now().Add(time.Hour)
	if parsed, err := time.Parse(time.RFC3339, out.ExpiresAt); err == nil {
		expiresAt = parsed
	}
	return out.AccessToken, expiresAt, nil
}

func (p *PluginService) fetchJSON(baseURL, token, path string, limit int64) ([]byte, error) {
	req, err := http.NewRequest(http.MethodGet, baseURL+path, nil)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+token)

	resp, err := httpClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	data, err := io.ReadAll(io.LimitReader(resp.Body, limit))
	if err != nil {
		return nil, err
	}
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("HTTP %s: %s", resp.Status, apiError(data))
	}
	return data, nil
}

func (p *PluginService) fetchFileOptions(baseURL, token string, schema []byte) (map[string]any, error) {
	var document struct {
		Fields []struct {
			Endpoint string `json:"fileOptionsEndpoint"`
		} `json:"fields"`
	}
	if err := json.Unmarshal(schema, &document); err != nil {
		return nil, fmt.Errorf("invalid schema fields: %w", err)
	}
	result := make(map[string]any)
	for _, field := range document.Fields {
		if field.Endpoint == "" {
			continue
		}
		if _, exists := result[field.Endpoint]; exists {
			continue
		}
		data, err := p.fetchJSON(baseURL, token, field.Endpoint, 4<<20)
		if err != nil {
			return nil, fmt.Errorf("%s: %w", field.Endpoint, err)
		}
		var response struct {
			Files []map[string]any `json:"files"`
		}
		if err := json.Unmarshal(data, &response); err != nil {
			return nil, fmt.Errorf("invalid file options from %s: %w", field.Endpoint, err)
		}
		result[field.Endpoint] = response.Files
	}
	return result, nil
}

func (p *PluginService) fetchPresets(baseURL, token string) ([]map[string]any, error) {
	data, err := p.fetchJSON(baseURL, token, "/api/v1/presets", 1<<20)
	if err != nil {
		return nil, err
	}
	var list struct {
		Presets []string `json:"presets"`
	}
	if err := json.Unmarshal(data, &list); err != nil {
		return nil, fmt.Errorf("invalid preset list: %w", err)
	}

	presets := make([]map[string]any, 0, len(list.Presets))
	for _, name := range list.Presets {
		presetURL := baseURL + "/api/v1/presets/" + url.PathEscape(name)
		req, err := http.NewRequest(http.MethodGet, presetURL, nil)
		if err != nil {
			continue
		}
		req.Header.Set("Authorization", "Bearer "+token)
		resp, err := httpClient.Do(req)
		if err != nil {
			continue
		}
		body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		resp.Body.Close()
		if resp.StatusCode != http.StatusOK {
			continue
		}
		var preset map[string]any
		if json.Unmarshal(body, &preset) == nil {
			presets = append(presets, preset)
		}
	}
	return presets, nil
}

// submitArtifact posts the multipart build request and returns the artifact
// summary returned by the API (202 Accepted).
func (p *PluginService) submitArtifact(baseURL, token string, request buildRequest) (map[string]any, error) {
	var body bytes.Buffer
	writer := multipart.NewWriter(&body)

	configJSON, err := json.Marshal(request.Configuration)
	if err != nil {
		return nil, fmt.Errorf("configuration cannot be serialized: %w", err)
	}
	if err := writer.WriteField("configuration", string(configJSON)); err != nil {
		return nil, err
	}

	if request.Payload != nil && request.PayloadReference != "" {
		return nil, fmt.Errorf("supply either payload or payload_reference, not both")
	}
	if request.PayloadReference != "" {
		if err := writer.WriteField("payload_reference", request.PayloadReference); err != nil {
			return nil, err
		}
	}

	if request.Payload != nil {
		data, err := base64.StdEncoding.DecodeString(request.Payload.Base64)
		if err != nil {
			return nil, fmt.Errorf("payload is not valid base64: %w", err)
		}
		part, err := createFilePart(writer, "payload", uploadName(request.Payload.Name, "payload.bin"), "application/octet-stream")
		if err != nil {
			return nil, err
		}
		if _, err := part.Write(data); err != nil {
			return nil, err
		}
	}

	fieldPaths := make([]string, 0, len(request.Attachments))
	for _, attachment := range request.Attachments {
		data, err := base64.StdEncoding.DecodeString(attachment.Base64)
		if err != nil {
			return nil, fmt.Errorf("attachment %s is not valid base64: %w", attachment.Path, err)
		}
		part, err := createFilePart(writer, "attachments", uploadName(attachment.Name, "upload.bin"), "application/octet-stream")
		if err != nil {
			return nil, err
		}
		if _, err := part.Write(data); err != nil {
			return nil, err
		}
		fieldPaths = append(fieldPaths, attachment.Path)
	}
	if len(fieldPaths) > 0 {
		pathsJSON, _ := json.Marshal(fieldPaths)
		if err := writer.WriteField("attachment_fields", string(pathsJSON)); err != nil {
			return nil, err
		}
	}
	if err := writer.Close(); err != nil {
		return nil, err
	}

	req, err := http.NewRequest(http.MethodPost, baseURL+"/api/v1/artifacts", &body)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("Content-Type", writer.FormDataContentType())

	resp, err := httpClient.Do(req)
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	if resp.StatusCode != http.StatusAccepted {
		return nil, fmt.Errorf("HTTP %s: %s", resp.Status, apiError(data))
	}

	var summary map[string]any
	if err := json.Unmarshal(data, &summary); err != nil {
		return nil, fmt.Errorf("build server returned an invalid response: %w", err)
	}
	if summary["id"] == nil || summary["id"] == "" {
		return nil, fmt.Errorf("build server response did not include a build id")
	}
	return summary, nil
}

// pollAndDeliver follows the build until a terminal state, pushing status
// changes to the operator and finally the built artifact itself.
func (p *PluginService) pollAndDeliver(operator string, cfg storedConfig, buildID string) {
	defer func() {
		if r := recover(); r != nil {
			p.sendClientMsg(operator, "error", fmt.Sprintf("build follow-up failed: %v", r))
		}
	}()

	deadline := time.Now().Add(pollTimeout)
	lastStatus := ""

	for {
		token, err := p.tokenFor(operator, cfg)
		if err != nil {
			p.sendClientMsg(operator, "error", "Veles login failed while following the build: "+err.Error())
			return
		}

		data, err := p.fetchJSON(cfg.URL, token, "/api/v1/artifacts/"+url.PathEscape(buildID)+"/status", 1<<20)
		if err != nil {
			p.sendClientMsg(operator, "error", "could not fetch the build status: "+err.Error())
			return
		}
		var summary map[string]any
		if err := json.Unmarshal(data, &summary); err != nil {
			p.sendClientMsg(operator, "error", "invalid build status response: "+err.Error())
			return
		}

		status, _ := summary["status"].(string)
		if status != lastStatus {
			lastStatus = status
			p.send(operator, map[string]any{"type": "build_status", "artifact": summary})
		}

		switch status {
		case "succeeded":
			p.deliverArtifact(operator, cfg, token, buildID)
			return
		case "failed", "cancelled":
			if logTail, err := p.fetchLogTail(cfg.URL, token, buildID); err == nil && logTail != "" {
				p.send(operator, map[string]any{"type": "build_log", "id": buildID, "log": logTail})
				ax_logf("[veles] build %s %s:\n%s", buildID, status, logTail)
			}
			return
		}

		if time.Now().After(deadline) {
			p.sendClientMsg(operator, "error",
				fmt.Sprintf("build %s did not finish within %s; check the Veles UI for its final state", buildID, pollTimeout))
			return
		}
		time.Sleep(pollInterval)
	}
}

func (p *PluginService) deliverArtifact(operator string, cfg storedConfig, token, buildID string) {
	p.sendArtifactDownloadStatus(operator, buildID, "downloading",
		"Build succeeded. Downloading the artifact from the Veles API.")

	// retry once: the download is idempotent and transient network stalls on
	// large bodies should not lose a finished build
	var (
		data     []byte
		filename string
		err      error
	)
	for attempt := 1; attempt <= 2; attempt++ {
		data, filename, err = p.downloadArtifact(cfg.URL, token, buildID)
		if err == nil {
			break
		}
		fmt.Printf("[%s] artifact download attempt %d for %s failed: %v\n", ServiceName, attempt, buildID, err)
		if attempt == 1 {
			p.sendArtifactDownloadStatus(operator, buildID, "retrying download",
				"The first download attempt failed. Retrying in 3 seconds…")
			time.Sleep(3 * time.Second)
		}
	}
	if err != nil {
		message := fmt.Sprintf(
			"Artifact download failed: %v. The build succeeded; download it from the Veles UI (build %s).", err, buildID)
		p.sendArtifactDownloadStatus(operator, buildID, "download failed", message)
		p.sendClientMsg(operator, "error", message)
		return
	}

	p.sendArtifactDownloadStatus(operator, buildID, "downloaded",
		fmt.Sprintf("Download complete (%d bytes). Preparing the save prompt.", len(data)))
	fmt.Printf("[%s] delivering artifact %s (%d bytes) to %s\n", ServiceName, buildID, len(data), operator)
	p.send(operator, map[string]any{
		"type":     "artifact",
		"id":       buildID,
		"filename": filename,
		"base64":   base64.StdEncoding.EncodeToString(data),
	})
}

func (p *PluginService) sendArtifactDownloadStatus(operator, buildID, status, message string) {
	p.send(operator, map[string]any{
		"type":    "artifact_download_status",
		"id":      buildID,
		"status":  status,
		"message": message,
	})
}

func (p *PluginService) downloadArtifact(baseURL, token, buildID string) ([]byte, string, error) {
	req, err := http.NewRequest(http.MethodGet, baseURL+"/api/v1/artifacts/"+url.PathEscape(buildID)+"/download", nil)
	if err != nil {
		return nil, "", err
	}
	req.Header.Set("Authorization", "Bearer "+token)

	resp, err := longHTTPClient().Do(req)
	if err != nil {
		return nil, "", err
	}
	defer resp.Body.Close()

	if resp.StatusCode != http.StatusOK {
		data, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
		return nil, "", fmt.Errorf("HTTP %s: %s", resp.Status, apiError(data))
	}

	data, err := io.ReadAll(io.LimitReader(resp.Body, maxDownload+1))
	if err != nil {
		return nil, "", err
	}
	if int64(len(data)) > maxDownload {
		return nil, "", fmt.Errorf("the artifact exceeds the %d MiB delivery limit", maxDownload>>20)
	}

	filename := contentDispositionName(resp.Header.Get("Content-Disposition"))
	if filename == "" {
		filename = "veles-" + buildID + ".bin"
	}
	return data, filename, nil
}

func (p *PluginService) fetchLogTail(baseURL, token, buildID string) (string, error) {
	req, err := http.NewRequest(http.MethodGet, baseURL+"/api/v1/artifacts/"+url.PathEscape(buildID)+"/log", nil)
	if err != nil {
		return "", err
	}
	req.Header.Set("Authorization", "Bearer "+token)

	resp, err := longHTTPClient().Do(req)
	if err != nil {
		return "", err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return "", fmt.Errorf("HTTP %s", resp.Status)
	}

	data, err := io.ReadAll(io.LimitReader(resp.Body, 8<<20))
	if err != nil {
		return "", err
	}
	log := string(data)
	if len(log) > maxLogTailSent {
		log = log[len(log)-maxLogTailSent:]
	}
	return log, nil
}

/// helpers

// normalizeURL accepts "http://host:port", "https://host" or a bare "host"
// (http and port 8000 are assumed) and returns a normalized base URL without
// a trailing slash.
func normalizeURL(raw string) (string, error) {
	raw = strings.TrimSpace(raw)
	if raw == "" {
		return "", nil
	}
	bareAddress := !strings.Contains(raw, "://")
	if bareAddress {
		raw = "http://" + raw
	}
	parsed, err := url.Parse(raw)
	if err != nil || parsed.Hostname() == "" {
		return "", fmt.Errorf("enter a valid Veles server URL or IP")
	}
	if parsed.Scheme != "http" && parsed.Scheme != "https" {
		return "", fmt.Errorf("Veles server URL must use http or https")
	}
	if parsed.RawQuery != "" || parsed.Fragment != "" {
		return "", fmt.Errorf("Veles server URL cannot contain a query or fragment")
	}
	if bareAddress && parsed.Port() == "" {
		parsed.Host = net.JoinHostPort(parsed.Hostname(), "8000")
	}
	return strings.TrimRight(parsed.String(), "/"), nil
}

func createFilePart(writer *multipart.Writer, field, fileName, contentType string) (io.Writer, error) {
	header := make(textproto.MIMEHeader)
	header.Set("Content-Disposition", mime.FormatMediaType("form-data", map[string]string{
		"name": field, "filename": filepath.Base(fileName),
	}))
	header.Set("Content-Type", contentType)
	return writer.CreatePart(header)
}

// uploadName keeps the file extension (which the Veles API uses to name the
// stored input) but never trusts the raw name from the network.
func uploadName(name, fallback string) string {
	name = filepath.Base(strings.TrimSpace(name))
	if name == "" || name == "." || name == "/" {
		return fallback
	}
	return name
}

var contentDispositionNameRe = regexp.MustCompile(`filename\*?=(?:UTF-8'')?"?([^";]+)"?`)

func contentDispositionName(header string) string {
	if header == "" {
		return ""
	}
	match := contentDispositionNameRe.FindStringSubmatch(header)
	if match == nil {
		return ""
	}
	return filepath.Base(match[1])
}

func ax_logf(format string, args ...any) {
	fmt.Printf(format+"\n", args...)
}

func apiError(body []byte) string {
	var response struct {
		Detail any `json:"detail"`
	}
	if json.Unmarshal(body, &response) == nil && response.Detail != nil {
		if detail, ok := response.Detail.(string); ok {
			return detail
		}
		encoded, _ := json.Marshal(response.Detail)
		return string(encoded)
	}
	message := strings.TrimSpace(string(body))
	if message == "" {
		return "empty response"
	}
	return message
}

func (p *PluginService) send(operator string, value any) {
	data, err := json.Marshal(value)
	if err == nil {
		p.ts.TsServiceSendDataClient(operator, ServiceName, string(data))
	}
}

func (p *PluginService) sendClientMsg(operator, typ, message string) {
	p.send(operator, map[string]string{"type": typ, "message": message})
}
