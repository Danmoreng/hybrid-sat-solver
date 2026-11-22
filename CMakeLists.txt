cmake_minimum_required(VERSION 3.20)
project(hybrid_sat LANGUAGES CXX)

option(SAT_SANITIZE "Enable address and undefined behavior sanitizers" OFF)
set(CADICAL_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/.deps/src/cadical"
    CACHE PATH "CaDiCaL source checkout")
set(CADICAL_BUILD_DIR "${CADICAL_SOURCE_DIR}/build"
    CACHE PATH "Directory containing the CaDiCaL static library")
if(NOT EXISTS "${CADICAL_BUILD_DIR}/libcadical.a")
    message(FATAL_ERROR "Build the pinned dependencies with tools/build_deps.py first")
endif()

add_executable(hybrid-sat src/main.cpp src/dimacs.cpp src/backend.cpp)
target_compile_features(hybrid-sat PRIVATE cxx_std_20)
target_compile_options(hybrid-sat PRIVATE -Wall -Wextra -Wpedantic)
target_include_directories(hybrid-sat SYSTEM PRIVATE "${CADICAL_SOURCE_DIR}/src")
target_link_libraries(hybrid-sat PRIVATE "${CADICAL_BUILD_DIR}/libcadical.a")
if(SAT_SANITIZE)
    target_compile_options(hybrid-sat PRIVATE
        -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -fno-pie)
    target_link_options(hybrid-sat PRIVATE -fsanitize=address,undefined -no-pie)
endif()

enable_testing()
find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
add_custom_target(candidate_build_record ALL
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tools/record_candidate_build.py"
            "$<TARGET_FILE:hybrid-sat>" "${CADICAL_BUILD_DIR}/libcadical.a" "${CMAKE_BUILD_TYPE}"
    DEPENDS hybrid-sat
    VERBATIM)
add_test(NAME correctness
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/correctness.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(correctness PROPERTIES TIMEOUT 120)
