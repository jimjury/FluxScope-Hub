idf_component_register(SRCS "recording.c" "live_capture.c" "main.c" "ota.c" "ota_stream.c" "app_ota.c" "web_ota.c" "web_ota_io.c" "web_ota_json.c" "mobile_access.c" "device_access.c" "sd_resources.c" "campus_access.c" INCLUDE_DIRS "." EMBED_TXTFILES "health.html" "ota_trust.pem" PRIV_REQUIRES esp_wifi esp_netif esp_event esp_http_server esp_http_client esp-tls esp_timer esp_driver_gpio esp_driver_uart nvs_flash spiffs json mbedtls lwip app_update esp_partition spi_flash mdns fatfs sdmmc esp_driver_sdspi esp_driver_spi)

# Pin-compatible SDK adapters: preserve native return values, observe only the
# owning OTA task, and use SPIFFS' own quick-GC API rather than raw Flash erases.
idf_component_get_property(hub_spiffs_dir spiffs COMPONENT_DIR)
include("${CMAKE_CURRENT_LIST_DIR}/spiffs_checked_erase.cmake")
include("${CMAKE_CURRENT_LIST_DIR}/http_client_checked_read.cmake")
target_include_directories(${COMPONENT_LIB} PRIVATE "${hub_spiffs_dir}/spiffs/src")
foreach(hub_wrap SPIFFS_open SPIFFS_write SPIFFS_read SPIFFS_close SPIFFS_fflush SPIFFS_remove SPIFFS_gc SPIFFS_info esp_partition_write esp_partition_erase_range)
    target_link_options(${COMPONENT_LIB} INTERFACE "-Wl,--wrap=${hub_wrap}")
endforeach()

if(DEFINED ENV{GITHUB_SHA})
    target_compile_definitions(${COMPONENT_LIB} PRIVATE HUB_BUILD_SHA=\"$ENV{GITHUB_SHA}\")
else()
    target_compile_definitions(${COMPONENT_LIB} PRIVATE HUB_BUILD_SHA=\"local-build\")
endif()

file(READ "${CMAKE_CURRENT_LIST_DIR}/../VERSION" HUB_VERSION)
string(STRIP "${HUB_VERSION}" HUB_VERSION)
target_compile_definitions(${COMPONENT_LIB} PRIVATE HUB_VERSION=\"${HUB_VERSION}\")

# Keep IPv4 forwarding closed except during the explicitly authorized AP session.
idf_component_get_property(hub_lwip lwip COMPONENT_LIB)
target_include_directories(${hub_lwip} PRIVATE "${CMAKE_CURRENT_LIST_DIR}")
target_compile_definitions(${hub_lwip} PRIVATE ESP_IDF_LWIP_HOOK_FILENAME=\"campus_lwip_hooks.h\")
