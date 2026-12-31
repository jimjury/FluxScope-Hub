#include "ota_stream.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#define STREAM_POLL_MS 2000
#define STREAM_CONNECT_MS 8000
#define STREAM_STALL_US (60LL * 1000000)
#define STREAM_REDIRECTS 10

static esp_err_t check(const ota_stream_policy_t *p) {
    if (p->cancelled(p->context)) return ESP_ERR_INVALID_STATE;
    esp_err_t error = p->error(p->context);
    if (error != ESP_OK) return error;
    return esp_timer_get_time() >= p->deadline_us ? ESP_ERR_TIMEOUT : ESP_OK;
}

static esp_err_t timeout(esp_http_client_handle_t client,
                         const ota_stream_policy_t *p, int64_t last, int maximum) {
    esp_err_t error = check(p);
    if (error != ESP_OK) return error;
    int64_t now = esp_timer_get_time(), left = p->deadline_us - now;
    int64_t stall = STREAM_STALL_US - (now - last);
    if (stall <= 0) return ESP_ERR_HTTP_READ_TIMEOUT;
    if (left > stall) left = stall;
    if (left / 1000 < maximum) maximum = (int)(left / 1000);
    if (maximum < 1) return ESP_ERR_TIMEOUT;
    return esp_http_client_set_timeout_ms(client, maximum);
}

esp_err_t ota_stream_receive(esp_http_client_handle_t client,
                             const ota_stream_policy_t *p) {
    if (!client || !p || !p->cancelled || !p->error || !p->received ||
        !p->expected || !p->deadline_us) return ESP_ERR_INVALID_ARG;
    uint8_t scratch[1024];
    for (unsigned redirect = 0; redirect <= STREAM_REDIRECTS; ++redirect) {
        int64_t last = esp_timer_get_time();
        esp_err_t error = timeout(client, p, last, STREAM_CONNECT_MS);
        if (error != ESP_OK) return error;
        /* Includes relative redirects resolved by IDF. Never send an HTTP
         * request after an HTTPS-to-HTTP redirect. No credential headers exist. */
        if (esp_http_client_get_transport_type(client) != HTTP_TRANSPORT_OVER_SSL)
            return ESP_ERR_INVALID_ARG;
        error = esp_http_client_open(client, 0);
        if (error != ESP_OK) return error;
        int64_t length;
        for (;;) {
            error = timeout(client, p, last, STREAM_POLL_MS);
            if (error != ESP_OK) return error;
            length = esp_http_client_fetch_headers(client);
            error = check(p);
            if (error != ESP_OK) return error;
            if (length != -ESP_ERR_HTTP_EAGAIN) break;
            vTaskDelay(1);
        }
        if (length < 0) return ESP_ERR_HTTP_FETCH_HEADER;
        int status = esp_http_client_get_status_code(client);
        if (status == 301 || status == 302 || status == 303 ||
            status == 307 || status == 308) {
            if (redirect == STREAM_REDIRECTS) return ESP_ERR_HTTP_MAX_REDIRECT;
            error = esp_http_client_set_redirection(client);
            if (error != ESP_OK) return error;
            esp_http_client_close(client);
            continue;
        }
        /* Caller preserves HTTP status and the existing HTTP retry policy. */
        if (status != 200) return ESP_OK;
        if (!esp_http_client_is_chunked_response(client) &&
            esp_http_client_get_content_length(client) != (int64_t)p->expected)
            return ESP_ERR_INVALID_SIZE;
        last = esp_timer_get_time();
        size_t received = p->received(p->context);
        for (;;) {
            error = timeout(client, p, last, STREAM_POLL_MS);
            if (error != ESP_OK) return error;
            /* fetch_headers may already have dispatched the complete body.
             * Cached body bytes must not be accepted by the callback twice. */
            if (esp_http_client_is_complete_data_received(client))
                return p->received(p->context) == p->expected ? ESP_OK : ESP_ERR_INVALID_SIZE;
            int n = esp_http_client_read(client, (char *)scratch, sizeof(scratch));
            error = check(p);
            if (error != ESP_OK) return error;
            size_t current = p->received(p->context);
            if (current > p->expected) return ESP_ERR_INVALID_SIZE;
            if (current > received) { received = current; last = esp_timer_get_time(); }
            if (n == -ESP_ERR_HTTP_EAGAIN) { vTaskDelay(1); continue; }
            if (n < 0) return ESP_FAIL;
            if (n == 0 && !esp_http_client_is_complete_data_received(client))
                return ESP_ERR_HTTP_INCOMPLETE_DATA;
        }
    }
    return ESP_ERR_HTTP_MAX_REDIRECT;
}
