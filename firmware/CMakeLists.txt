cmake_minimum_required(VERSION 3.16)
include($ENV{IDF_PATH}/tools/cmake/project.cmake)
project(fluxscope_hub)
spiffs_create_partition_image(web ${CMAKE_CURRENT_SOURCE_DIR}/web_image FLASH_IN_PROJECT)
