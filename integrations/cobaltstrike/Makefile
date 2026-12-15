JAVA_RELEASE ?= 11
BUILD_DIR := build/classes
JAR := veles-http.jar
SOURCE := src/VelesHttp.java

.PHONY: all clean syntax test

all: $(JAR)

$(JAR): $(SOURCE)
	rm -rf build
	mkdir -p $(BUILD_DIR)
	javac --release $(JAVA_RELEASE) -d $(BUILD_DIR) $(SOURCE)
	jar --create --file $(JAR) -C $(BUILD_DIR) .

syntax:
	@test -n "$(CS_CLIENT_JAR)" || (echo "Set CS_CLIENT_JAR to cobaltstrike-client.jar" >&2; exit 1)
	javac -cp "$(CS_CLIENT_JAR)" -d /tmp tests/SleepCompile.java
	java -cp "/tmp:$(CS_CLIENT_JAR)" SleepCompile veles.cna

test: all syntax
	CS_CLIENT_JAR="$(CS_CLIENT_JAR)" tests/test.sh

clean:
	rm -rf build $(JAR)
