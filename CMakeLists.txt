cmake_minimum_required(VERSION 3.20)
project(hybrid_sat LANGUAGES CXX)

option(SAT_SANITIZE "Enable address and undefined behavior sanitizers" OFF)
option(SAT_DEFER_CRYPTO "Load the pinned OpenSSL shared library only on the first input digest" OFF)
set(CADICAL_SOURCE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/.deps/src/cadical"
    CACHE PATH "CaDiCaL source checkout")
set(CADICAL_BUILD_DIR "${CADICAL_SOURCE_DIR}/build"
    CACHE PATH "Directory containing the CaDiCaL static library")
if(NOT EXISTS "${CADICAL_BUILD_DIR}/libcadical.a")
    message(FATAL_ERROR "Build the pinned dependencies with tools/build_deps.py first")
endif()

add_library(xor_kernel STATIC src/algebra/xor.cpp)
target_compile_features(xor_kernel PUBLIC cxx_std_20)
target_include_directories(xor_kernel PUBLIC "${CMAKE_CURRENT_SOURCE_DIR}/src")

find_package(OpenSSL REQUIRED COMPONENTS Crypto)
add_library(xor_adapter STATIC src/algebra/propagator.cpp src/xor_certificate.cpp)
target_include_directories(xor_adapter SYSTEM PUBLIC "${CADICAL_SOURCE_DIR}/src")
target_link_libraries(xor_adapter PUBLIC xor_kernel "${CADICAL_BUILD_DIR}/libcadical.a")
add_executable(hybrid-sat src/main.cpp src/batch.cpp src/counting.cpp src/dimacs.cpp src/backend.cpp src/decomposition.cpp src/policy.cpp src/walk.cpp
    src/circuit/aiger.cpp src/circuit/query.cpp src/circuit/optimize.cpp src/circuit/command.cpp
    src/circuit/recover.cpp src/circuit/packed.cpp
    src/circuit/packed_codegen.cpp src/circuit/packed_cuts.cpp src/circuit/cardinality.cpp src/circuit/arithmetic.cpp
    src/algebra/anf.cpp src/algebra/pb.cpp src/algebra/xnf.cpp)
target_compile_features(hybrid-sat PRIVATE cxx_std_20)
target_link_libraries(hybrid-sat PRIVATE xor_adapter)
if(SAT_DEFER_CRYPTO)
    if(NOT CMAKE_SYSTEM_NAME STREQUAL "Linux" OR NOT OPENSSL_CRYPTO_LIBRARY MATCHES "\\.so(\\.|$)")
        message(FATAL_ERROR "SAT_DEFER_CRYPTO requires shared OpenSSL on Linux")
    endif()
    target_include_directories(hybrid-sat SYSTEM PRIVATE "${OPENSSL_INCLUDE_DIR}")
    target_compile_definitions(hybrid-sat PRIVATE SAT_CRYPTO_PATH="$<TARGET_FILE:OpenSSL::Crypto>")
    target_link_libraries(hybrid-sat PRIVATE "${CMAKE_DL_LIBS}")
else()
    target_link_libraries(hybrid-sat PRIVATE OpenSSL::Crypto)
endif()

add_executable(xor-kernel-test tests/xor_kernel.cpp)
target_link_libraries(xor-kernel-test PRIVATE xor_kernel)
add_executable(xor-trail-test tests/xor_trail.cpp)
target_link_libraries(xor-trail-test PRIVATE xor_adapter)
add_executable(cnf-session-test tests/backend_session.cpp src/backend.cpp src/walk.cpp src/dimacs.cpp)
target_link_libraries(cnf-session-test PRIVATE xor_adapter)
add_executable(packed-codegen-test tests/packed_codegen.cpp src/circuit/packed_codegen.cpp)
target_compile_features(packed-codegen-test PRIVATE cxx_std_20)
target_include_directories(packed-codegen-test PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
add_executable(share-proof-check tools/validate/sharing.cpp src/dimacs.cpp)
target_compile_features(share-proof-check PRIVATE cxx_std_20)
target_include_directories(share-proof-check PRIVATE "${CMAKE_CURRENT_SOURCE_DIR}/src")
target_link_libraries(share-proof-check PRIVATE OpenSSL::Crypto)
foreach(target hybrid-sat xor_kernel xor_adapter xor-kernel-test xor-trail-test cnf-session-test packed-codegen-test share-proof-check)
    target_compile_options(${target} PRIVATE -Wall -Wextra -Wpedantic)
    if(SAT_SANITIZE)
        target_compile_options(${target} PRIVATE
            -fsanitize=address,undefined -fno-sanitize-recover=all -fno-omit-frame-pointer -fno-pie)
        target_link_options(${target} PRIVATE -fsanitize=address,undefined -no-pie)
    endif()
endforeach()

enable_testing()
add_test(NAME xor-kernel COMMAND xor-kernel-test)
add_test(NAME xor-trail COMMAND xor-trail-test)
add_test(NAME cnf-session COMMAND cnf-session-test)
add_test(NAME packed-codegen COMMAND packed-codegen-test)
find_package(Python3 3.10 REQUIRED COMPONENTS Interpreter)
add_custom_target(candidate_build_record ALL
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tools/record_candidate_build.py"
            "$<TARGET_FILE:hybrid-sat>" "${CADICAL_BUILD_DIR}/libcadical.a" "${CMAKE_BUILD_TYPE}"
            "$<TARGET_FILE:OpenSSL::Crypto>"
    DEPENDS hybrid-sat
    VERBATIM)
add_test(NAME correctness
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/correctness.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(correctness PROPERTIES TIMEOUT 120)
add_test(NAME xor-certificate
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/xor_certificate.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(xor-certificate PROPERTIES TIMEOUT 120)
add_test(NAME circuit
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/circuit.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(circuit PROPERTIES TIMEOUT 120)
add_test(NAME anf
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/anf.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(anf PROPERTIES TIMEOUT 120)
add_test(NAME cardinality
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/cardinality.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(cardinality PROPERTIES TIMEOUT 120)
add_test(NAME decomposition
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/decomposition.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(decomposition PROPERTIES TIMEOUT 120)
add_test(NAME policy
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/policy.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(policy PROPERTIES TIMEOUT 120)
add_test(NAME pseudo-boolean
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/pb.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(pseudo-boolean PROPERTIES TIMEOUT 120)
add_test(NAME multiplier-polynomial
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/multiplier.py")
add_test(NAME xnf
    COMMAND "${Python3_EXECUTABLE}" "${CMAKE_CURRENT_SOURCE_DIR}/tests/xnf.py"
            --candidate "$<TARGET_FILE:hybrid-sat>")
set_tests_properties(xnf PROPERTIES TIMEOUT 120)
