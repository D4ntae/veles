package veles.integrations;

import java.io.*;
import java.net.HttpURLConnection;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Base64;

/** Small Java 11 bridge used because Sleep cannot reliably invoke JDK-internal
 * HttpURLConnection implementations on modular JDKs. All public arguments and
 * return values are strings so Aggressor's Java bridge preserves their types. */
public final class VelesHttp {
    private VelesHttp() {}

    public static String request(String method, String url, String token, String body,
                                 String contentType, String connectTimeout,
                                 String readTimeout) {
        HttpURLConnection connection = null;
        try {
            connection = open(method, url, token, connectTimeout, readTimeout);
            connection.setRequestProperty("Accept", "application/json");
            if (body != null && !body.isEmpty()) {
                byte[] bytes = body.getBytes(StandardCharsets.UTF_8);
                connection.setDoOutput(true);
                connection.setRequestProperty("Content-Type", contentType);
                connection.setFixedLengthStreamingMode(bytes.length);
                try (OutputStream output = new BufferedOutputStream(connection.getOutputStream())) {
                    output.write(bytes);
                }
            }
            return response(connection);
        } catch (Exception exception) {
            return "0\n" + message(exception);
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    public static String postArtifact(String url, String token, String configuration,
                                      String payloadPath, String payloadReference,
                                      String attachmentSpec, String attachmentFields,
                                      String connectTimeout, String readTimeout) {
        HttpURLConnection connection = null;
        try {
            String boundary = "----VelesCS" + System.currentTimeMillis();
            connection = open("POST", url, token, connectTimeout, readTimeout);
            connection.setDoOutput(true);
            connection.setChunkedStreamingMode(64 * 1024);
            connection.setRequestProperty("Content-Type", "multipart/form-data; boundary=" + boundary);
            try (DataOutputStream output = new DataOutputStream(
                    new BufferedOutputStream(connection.getOutputStream()))) {
                textPart(output, boundary, "configuration", configuration);
                if (payloadPath != null && !payloadPath.isEmpty()
                        && payloadReference != null && !payloadReference.isEmpty()) {
                    throw new IllegalArgumentException(
                            "supply either payload or payload_reference, not both");
                }
                if (payloadReference != null && !payloadReference.isEmpty()) {
                    textPart(output, boundary, "payload_reference", payloadReference);
                }
                if (payloadPath != null && !payloadPath.isEmpty()) {
                    Path payload = Path.of(payloadPath);
                    filePart(output, boundary, "payload", payload.getFileName().toString(), payload);
                }
                if (attachmentSpec != null && !attachmentSpec.isEmpty()) {
                    for (String line : attachmentSpec.split("\\n")) {
                        if (line.isEmpty()) continue;
                        String[] pair = line.split(":", 2);
                        if (pair.length != 2) continue;
                        String name = decode(pair[0]);
                        Path path = Path.of(decode(pair[1]));
                        filePart(output, boundary, "attachments", name, path);
                    }
                }
                textPart(output, boundary, "attachment_fields", attachmentFields);
                output.writeBytes("--" + boundary + "--\r\n");
            }
            return response(connection);
        } catch (Exception exception) {
            return "0\n" + message(exception);
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    public static String download(String url, String token, String destination,
                                  String connectTimeout, String readTimeout) {
        HttpURLConnection connection = null;
        try {
            connection = open("GET", url, token, connectTimeout, readTimeout);
            int code = connection.getResponseCode();
            if (code != 200) return code + "\n" + read(connection.getErrorStream());
            long copied;
            try (InputStream input = new BufferedInputStream(connection.getInputStream());
                 OutputStream output = new BufferedOutputStream(new FileOutputStream(destination))) {
                copied = input.transferTo(output);
            }
            return "200\n" + copied;
        } catch (Exception exception) {
            return "0\n" + message(exception);
        } finally {
            if (connection != null) connection.disconnect();
        }
    }

    private static HttpURLConnection open(String method, String url, String token,
                                           String connectTimeout, String readTimeout) throws IOException {
        HttpURLConnection connection = (HttpURLConnection) new URL(url).openConnection();
        connection.setRequestMethod(method);
        connection.setConnectTimeout(Integer.parseInt(connectTimeout));
        connection.setReadTimeout(Integer.parseInt(readTimeout));
        if (token != null && !token.isEmpty()) {
            connection.setRequestProperty("Authorization", "Bearer " + token);
        }
        return connection;
    }

    private static String response(HttpURLConnection connection) throws IOException {
        int code = connection.getResponseCode();
        InputStream stream = code >= 200 && code < 400
                ? connection.getInputStream() : connection.getErrorStream();
        return code + "\n" + read(stream);
    }

    private static String read(InputStream stream) throws IOException {
        if (stream == null) return "";
        try (InputStream input = stream) {
            return new String(input.readAllBytes(), StandardCharsets.UTF_8);
        }
    }

    private static void textPart(DataOutputStream output, String boundary,
                                 String name, String value) throws IOException {
        output.writeBytes("--" + boundary + "\r\n");
        output.writeBytes("Content-Disposition: form-data; name=\"" + name + "\"\r\n\r\n");
        output.write(value.getBytes(StandardCharsets.UTF_8));
        output.writeBytes("\r\n");
    }

    private static void filePart(DataOutputStream output, String boundary,
                                 String field, String filename, Path path) throws IOException {
        output.writeBytes("--" + boundary + "\r\n");
        output.writeBytes("Content-Disposition: form-data; name=\"" + field
                + "\"; filename=\"" + filename.replace("\"", "") + "\"\r\n");
        output.writeBytes("Content-Type: application/octet-stream\r\n\r\n");
        Files.copy(path, output);
        output.writeBytes("\r\n");
    }

    public static String encode(String value) {
        return Base64.getEncoder().encodeToString(value.getBytes(StandardCharsets.UTF_8));
    }

    private static String decode(String value) {
        return new String(Base64.getDecoder().decode(value), StandardCharsets.UTF_8);
    }

    private static String message(Exception exception) {
        Throwable cause = exception;
        while (cause.getCause() != null) cause = cause.getCause();
        String message = cause.getMessage();
        return cause.getClass().getSimpleName() + (message == null ? "" : ": " + message);
    }
}
