# Build the plugin so its .so is ABI-compatible with your team server binary.
#
# Go plugins refuse to load unless the plugin and the server were built in a
# MATCHING environment. Four things must line up, each with its own failure:
#
#   * Go patch version            -> "different version of package internal/..."
#   * GOEXPERIMENT set            -> "different version of package internal/goexperiment"
#   * axc2 module version         -> "different version of package .../axc2"
#   * the toolchain + module-cache path used to compile shared packages
#     (Go embeds source paths in each package's fingerprint unless -trimpath,
#      and the stock server is built WITHOUT -trimpath) -> also surfaces as
#     "different version of package .../axc2"
#
# => Build the plugin the SAME way your server was built:
#      - server built on the host with `make server`      -> use `make`      (host)
#      - server built via `make docker-build-server(-ext)` -> use `make docker`
#
# Check your server's axc2 version any time:
#      make server-axc2 SERVER=/path/to/adaptixserver

PLUGIN       := veles_service
GOEXPERIMENT := jsonv2,greenteagc
AXC2_VERSION := v1.2.0
# Only used by the `docker` target; must match the image your server was built
# from. Pin it; the floating `golang:1.25-bookworm` tag drifts.
GO_IMAGE     := golang:1.25.4-bookworm

# Default: build with the host Go toolchain. This matches a server built on the
# host (the stock `make server` path) — same toolchain AND same module-cache
# path, which is what the plugin loader actually compares.
all: host

host: clean
	@ echo "    * Building $(PLUGIN) plugin on host toolchain (axc2 $(AXC2_VERSION))"
	@ command -v go >/dev/null || { echo "[ERROR] no 'go' on PATH; install Go or use 'make docker'"; exit 1; }
	@ mkdir dist
	@ cp config.yaml veles_service.axs ./dist/
	@ go mod edit -require=github.com/Adaptix-Framework/axc2@$(AXC2_VERSION)
	@ go mod tidy
	@ CGO_ENABLED=1 GOEXPERIMENT=$(GOEXPERIMENT) go build -buildmode=plugin -ldflags="-s -w" -o ./dist/$(PLUGIN).so pl_main.go
	@ echo "      done..."

# Build inside the server's Docker image. Use this ONLY if your server was built
# with the same image (make docker-build-server-ext).
docker: clean
	@ echo "    * Building $(PLUGIN) plugin in $(GO_IMAGE) (axc2 $(AXC2_VERSION))"
	@ mkdir dist
	@ cp config.yaml veles_service.axs ./dist/
	@ docker run --rm -v "$(CURDIR)":/src -w /src $(GO_IMAGE) \
		sh -c 'go mod edit -require=github.com/Adaptix-Framework/axc2@$(AXC2_VERSION) && \
			go mod tidy && CGO_ENABLED=1 GOEXPERIMENT=$(GOEXPERIMENT) \
			go build -buildmode=plugin -ldflags="-s -w" -o ./dist/$(PLUGIN).so pl_main.go && \
			chown -R $$(id -u 2>/dev/null):$$(id -g 2>/dev/null) dist 2>/dev/null || true'
	@ docker run --rm -v "$(CURDIR)":/src -w /src $(GO_IMAGE) chown -R "$$(id -u):$$(id -g)" dist
	@ echo "      done..."

# Print the axc2 version a given server binary was built with (needs host `go`).
# Usage: make server-axc2 SERVER=/path/to/adaptixserver
server-axc2:
	@ test -n "$(SERVER)" || { echo "usage: make server-axc2 SERVER=/path/to/adaptixserver"; exit 2; }
	@ go version -m "$(SERVER)" | awk '/Adaptix-Framework\/axc2/ {print "server " $$1 " built with axc2 " $$3 " (" $$4 ")"}'

clean:
	@ rm -rf dist

.PHONY: all host docker server-axc2 clean
