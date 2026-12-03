idf_component_register(SRCS "main.c" INCLUDE_DIRS "." PRIV_REQUIRES esp_wifi esp_netif esp_event esp_http_server esp_http_client esp_timer esp_driver_gpio nvs_flash spiffs json mbedtls lwip)

if(DEFINED ENV{GITHUB_SHA})
    target_compile_definitions(${COMPONENT_LIB} PRIVATE HUB_BUILD_SHA=\"$ENV{GITHUB_SHA}\")
else()
    target_compile_definitions(${COMPONENT_LIB} PRIVATE HUB_BUILD_SHA=\"local-build\")
endif()

file(READ "${CMAKE_CURRENT_LIST_DIR}/../../VERSION" HUB_VERSION)
string(STRIP "${HUB_VERSION}" HUB_VERSION)
target_compile_definitions(${COMPONENT_LIB} PRIVATE HUB_VERSION=\"${HUB_VERSION}\")
