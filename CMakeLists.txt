cmake_minimum_required(VERSION 3.24)

project(Abyss VERSION 0.1.0 LANGUAGES C CXX)

include(ProcessorCount)
enable_testing()

# The project supplies its own compilation database with native Abyss commands.
# CMake's exporter would overwrite it with host C++ commands for Verilator files.
set(CMAKE_EXPORT_COMPILE_COMMANDS OFF CACHE BOOL
    "Disable CMake compile_commands.json export" FORCE)

set(ABYSS_LLVM_SOURCE_DIR
    "${CMAKE_CURRENT_SOURCE_DIR}/llvm-project"
    CACHE PATH "Path to the LLVM monorepo")
set(ABYSS_LLVM_BUILD_DIR
    "${ABYSS_LLVM_SOURCE_DIR}/build"
    CACHE PATH "Path to the Abyss LLVM build tree")
set(ABYSS_TOOLCHAIN_BIN
    "${ABYSS_LLVM_BUILD_DIR}/bin"
    CACHE PATH "Directory containing the built Abyss LLVM binaries")
set(ABYSS_VENV
    "${CMAKE_CURRENT_SOURCE_DIR}/.venv"
    CACHE PATH "Python virtual environment created by tools/bootstrap_python_env.py")

if(WIN32)
  set(_abyss_python "${ABYSS_VENV}/Scripts/python.exe")
else()
  set(_abyss_python "${ABYSS_VENV}/bin/python")
endif()
set(ABYSS_PYTHON "${_abyss_python}" CACHE FILEPATH
    "Python interpreter for cocotb and development tools")

set(ABYSS_CLANG "${ABYSS_TOOLCHAIN_BIN}/clang" CACHE FILEPATH "Abyss clang")
set(ABYSS_LLVM_MC "${ABYSS_TOOLCHAIN_BIN}/llvm-mc" CACHE FILEPATH "LLVM MC")
set(ABYSS_LLVM_OBJCOPY "${ABYSS_TOOLCHAIN_BIN}/llvm-objcopy"
    CACHE FILEPATH "LLVM objcopy")
if(WIN32)
  set(ABYSS_LD_LLD "${ABYSS_TOOLCHAIN_BIN}/ld.lld.exe" CACHE FILEPATH "LLD")
else()
  set(ABYSS_LD_LLD "${ABYSS_TOOLCHAIN_BIN}/ld.lld" CACHE FILEPATH "LLD")
endif()
set(ABYSS_CLANG_TIDY "${ABYSS_TOOLCHAIN_BIN}/clang-tidy"
    CACHE FILEPATH "Abyss clang-tidy")

option(ABYSS_ENABLE_PROFILE "Enable cocotb/GPU cycle profiling" OFF)

ProcessorCount(_abyss_cpu_count)
if(_abyss_cpu_count EQUAL 0)
  set(_abyss_cpu_count 4)
endif()
math(EXPR _abyss_default_jobs "${_abyss_cpu_count} * 3 / 5")
if(_abyss_default_jobs LESS 4)
  set(_abyss_default_jobs 4)
endif()
if(_abyss_default_jobs GREATER 12)
  set(_abyss_default_jobs 12)
endif()
set(ABYSS_LLVM_JOBS "${_abyss_default_jobs}" CACHE STRING
    "Maximum parallel jobs for the nested LLVM build")
set(ABYSS_TEST_JOBS "${_abyss_default_jobs}" CACHE STRING
    "Maximum parallel CTest jobs")

if(NOT EXISTS "${ABYSS_PYTHON}")
  message(FATAL_ERROR
    "Python environment not found at ${ABYSS_VENV}.\n"
    "Deploy it independently, then configure again:\n"
    "  python3 tools/bootstrap_python_env.py --check")
endif()

foreach(_abyss_module cocotb cocotb_tools pytest)
  execute_process(
    COMMAND "${ABYSS_PYTHON}" -c "import ${_abyss_module}"
    RESULT_VARIABLE _abyss_import_result
    OUTPUT_QUIET
    ERROR_QUIET)
  if(NOT _abyss_import_result EQUAL 0)
    message(FATAL_ERROR
      "Python module '${_abyss_module}' is missing from ${ABYSS_VENV}.\n"
      "Refresh the independent environment with:\n"
      "  python3 tools/bootstrap_python_env.py --check")
  endif()
endforeach()

if(EXISTS "${CMAKE_CURRENT_SOURCE_DIR}/.verilator/bin/verilator")
  set(_abyss_default_verilator
      "${CMAKE_CURRENT_SOURCE_DIR}/.verilator/bin/verilator")
  find_program(ABYSS_VERILATOR NAMES verilator HINTS
               "${CMAKE_CURRENT_SOURCE_DIR}/.verilator/bin")
else()
  find_program(ABYSS_VERILATOR NAMES verilator REQUIRED)
endif()
set(ABYSS_VERILATOR "${_abyss_default_verilator}" CACHE FILEPATH
    "Verilator executable")
if(NOT ABYSS_VERILATOR)
  message(FATAL_ERROR "Verilator was not found")
endif()

execute_process(
  COMMAND "${ABYSS_VERILATOR}" --version
  OUTPUT_VARIABLE _abyss_verilator_version
  ERROR_VARIABLE _abyss_verilator_error
  RESULT_VARIABLE _abyss_verilator_result)
if(NOT _abyss_verilator_result EQUAL 0)
  message(FATAL_ERROR "Verilator failed to run:\n${_abyss_verilator_error}")
endif()
string(REGEX MATCH "[0-9]+\\.[0-9]+" _abyss_verilator_semver
       "${_abyss_verilator_version}")
if(_abyss_verilator_semver VERSION_LESS "5.036")
  message(FATAL_ERROR
    "Verilator ${_abyss_verilator_semver} is too old for cocotb 2.1; "
    "install Verilator 5.036 or newer")
endif()

if(ABYSS_VERILATOR MATCHES "/\\.verilator/bin/verilator$")
  set(VERILATOR_ROOT "${CMAKE_CURRENT_SOURCE_DIR}/.verilator/share/verilator")
elseif(EXISTS "/usr/share/verilator")
  set(VERILATOR_ROOT "/usr/share/verilator")
else()
  message(FATAL_ERROR "Unable to locate VERILATOR_ROOT for ${ABYSS_VERILATOR}")
endif()

execute_process(
  COMMAND "${ABYSS_PYTHON}" -m cocotb_tools.config --share
  OUTPUT_VARIABLE COCOTB_SHARE
  OUTPUT_STRIP_TRAILING_WHITESPACE
  RESULT_VARIABLE _abyss_share_result)
execute_process(
  COMMAND "${ABYSS_PYTHON}" -m cocotb_tools.config --lib-dir
  OUTPUT_VARIABLE COCOTB_LIBDIR
  OUTPUT_STRIP_TRAILING_WHITESPACE
  RESULT_VARIABLE _abyss_libdir_result)
if(NOT _abyss_share_result EQUAL 0 OR NOT _abyss_libdir_result EQUAL 0)
  message(FATAL_ERROR "Unable to query cocotb installation paths")
endif()

set(COCOTB_VERILATOR_MAIN "${COCOTB_SHARE}/lib/verilator/verilator.cpp")
if(NOT EXISTS "${COCOTB_VERILATOR_MAIN}")
  message(FATAL_ERROR "cocotb Verilator main not found: ${COCOTB_VERILATOR_MAIN}")
endif()
find_library(ABYSS_COCOTB_VPI
  NAMES cocotbvpi_verilator
  PATHS "${COCOTB_LIBDIR}"
  NO_DEFAULT_PATH
  REQUIRED)

set(ABYSS_STATIC_SCRIPT
    "${CMAKE_CURRENT_SOURCE_DIR}/tools/abyss_static_analysis.py")
set(ABYSS_COCOTB_RUNNER
    "${CMAKE_CURRENT_SOURCE_DIR}/tools/run_cocotb_test.py")
set(ABYSS_IDE_COMPILE_DB
    "${CMAKE_BINARY_DIR}/compile_commands.json")

file(GLOB_RECURSE ABYSS_C_SOURCES CONFIGURE_DEPENDS
     "${CMAKE_CURRENT_SOURCE_DIR}/test/*/src/*.c"
     "${CMAKE_CURRENT_SOURCE_DIR}/tools/examples/*.c")
file(GLOB_RECURSE ABYSS_KERNEL_HEADERS CONFIGURE_DEPENDS
     "${CMAKE_CURRENT_SOURCE_DIR}/tools/*.h"
     "${CMAKE_CURRENT_SOURCE_DIR}/test/helpers/*.h")

execute_process(
  COMMAND "${ABYSS_PYTHON}" "${ABYSS_STATIC_SCRIPT}"
          --root "${CMAKE_CURRENT_SOURCE_DIR}"
          --compiler "${ABYSS_CLANG}"
          --compile-db "${ABYSS_IDE_COMPILE_DB}"
          --compile-db-only
  RESULT_VARIABLE _abyss_compile_db_result
  OUTPUT_VARIABLE _abyss_compile_db_output
  ERROR_VARIABLE _abyss_compile_db_error)
if(NOT _abyss_compile_db_result EQUAL 0)
  message(FATAL_ERROR
          "Failed to generate compile_commands.json:\n"
          "${_abyss_compile_db_output}\n${_abyss_compile_db_error}")
endif()

set(ABYSS_LLVM_PROJECTS "clang;lld;clang-tools-extra")
if(WIN32)
  set(_abyss_lld_source "lld.exe")
  set(_abyss_lld_target "ld.lld.exe")
  set(_abyss_lld_command COMMAND "${CMAKE_COMMAND}" -E copy
      "${ABYSS_TOOLCHAIN_BIN}/lld.exe" "${ABYSS_LD_LLD}")
else()
  set(_abyss_lld_source "lld")
  set(_abyss_lld_target "ld.lld")
  set(_abyss_lld_command
      COMMAND "${CMAKE_COMMAND}" -E rm -f "${ABYSS_LD_LLD}"
      COMMAND "${CMAKE_COMMAND}" -E create_symlink
              "${_abyss_lld_source}" "${ABYSS_LD_LLD}")
endif()

file(GLOB_RECURSE ABYSS_TOOLCHAIN_SOURCES CONFIGURE_DEPENDS
     "${ABYSS_LLVM_SOURCE_DIR}/llvm/lib/Target/Abyss/*"
     "${ABYSS_LLVM_SOURCE_DIR}/clang/lib/Basic/Targets/Abyss.*")
set(ABYSS_TOOLCHAIN_STAMP "${CMAKE_BINARY_DIR}/abyss-toolchain.stamp")
if(NOT EXISTS "${ABYSS_LLVM_BUILD_DIR}/CMakeCache.txt")
  add_custom_command(
    OUTPUT "${ABYSS_TOOLCHAIN_STAMP}"
    COMMAND "${CMAKE_COMMAND}"
            -S "${ABYSS_LLVM_SOURCE_DIR}/llvm"
            -B "${ABYSS_LLVM_BUILD_DIR}"
            -G Ninja
            -DCMAKE_BUILD_TYPE=Release
            "-DLLVM_ENABLE_PROJECTS=${ABYSS_LLVM_PROJECTS}"
            -DLLVM_TARGETS_TO_BUILD=
            -DLLVM_EXPERIMENTAL_TARGETS_TO_BUILD=Abyss
            -DLLVM_INCLUDE_TESTS=OFF
            -DLLVM_INCLUDE_EXAMPLES=OFF
            -DLLVM_INCLUDE_BENCHMARKS=OFF
            -DCLANG_ENABLE_STATIC_ANALYZER=ON
            -DLLVM_ENABLE_ASSERTIONS=OFF
            -DLLVM_ENABLE_TERMINFO=OFF
            -DLLVM_ENABLE_ZLIB=OFF
            -DLLVM_ENABLE_ZSTD=OFF
            -DLLVM_ENABLE_LIBXML2=OFF
    COMMAND "${CMAKE_COMMAND}" --build "${ABYSS_LLVM_BUILD_DIR}"
            --target clang llvm-mc llvm-objcopy lld clang-tidy
            --parallel "${ABYSS_LLVM_JOBS}"
    ${_abyss_lld_command}
    COMMAND "${CMAKE_COMMAND}" -E touch "${ABYSS_TOOLCHAIN_STAMP}"
    DEPENDS ${ABYSS_TOOLCHAIN_SOURCES}
    COMMENT "Configuring and building the Abyss Clang/LLD toolchain"
    VERBATIM
    USES_TERMINAL)
else()
  add_custom_command(
    OUTPUT "${ABYSS_TOOLCHAIN_STAMP}"
    COMMAND "${CMAKE_COMMAND}" --build "${ABYSS_LLVM_BUILD_DIR}"
            --target clang llvm-mc llvm-objcopy lld clang-tidy
            --parallel "${ABYSS_LLVM_JOBS}"
    ${_abyss_lld_command}
    COMMAND "${CMAKE_COMMAND}" -E touch "${ABYSS_TOOLCHAIN_STAMP}"
    DEPENDS ${ABYSS_TOOLCHAIN_SOURCES}
    COMMENT "Building the Abyss Clang/LLD toolchain"
    VERBATIM
    USES_TERMINAL)
endif()
add_custom_target(abyss-toolchain DEPENDS "${ABYSS_TOOLCHAIN_STAMP}")

file(GLOB ABYSS_RTL_SOURCES CONFIGURE_DEPENDS
     "${CMAKE_CURRENT_SOURCE_DIR}/src/*.v")
list(SORT ABYSS_RTL_SOURCES)
set(ABYSS_VERILATOR_DIR "${CMAKE_BINARY_DIR}/verilator")
set(ABYSS_GPU_V "${ABYSS_VERILATOR_DIR}/gpu.v")
file(MAKE_DIRECTORY "${ABYSS_VERILATOR_DIR}")
set(_abyss_gpu_v "")
foreach(_abyss_rtl IN LISTS ABYSS_RTL_SOURCES)
  file(READ "${_abyss_rtl}" _abyss_rtl_text)
  string(APPEND _abyss_gpu_v "${_abyss_rtl_text}\n")
endforeach()
file(WRITE "${ABYSS_GPU_V}" "${_abyss_gpu_v}")

execute_process(
  COMMAND "${ABYSS_VERILATOR}" -cc --exe
          -Mdir "${ABYSS_VERILATOR_DIR}"
          --top-module gpu
          --vpi --public-flat-rw --prefix Vtop -o Vtop
          -Wno-fatal -Wno-PINMISSING -Wno-lint
          "${ABYSS_GPU_V}" "${COCOTB_VERILATOR_MAIN}"
  RESULT_VARIABLE _abyss_verilator_gen_result
  OUTPUT_VARIABLE _abyss_verilator_gen_output
  ERROR_VARIABLE _abyss_verilator_gen_error)
if(NOT _abyss_verilator_gen_result EQUAL 0)
  message(FATAL_ERROR
    "Verilator generation failed:\n"
    "${_abyss_verilator_gen_output}\n${_abyss_verilator_gen_error}")
endif()
file(REMOVE
  "${ABYSS_VERILATOR_DIR}/Vtop.mk"
  "${ABYSS_VERILATOR_DIR}/Vtop_classes.mk")

file(GLOB ABYSS_VERILATOR_SOURCES CONFIGURE_DEPENDS
     "${ABYSS_VERILATOR_DIR}/Vtop*.cpp")
list(SORT ABYSS_VERILATOR_SOURCES)
if(NOT ABYSS_VERILATOR_SOURCES)
  message(FATAL_ERROR "Verilator generated no C++ sources")
endif()
set(ABYSS_VERILATOR_RUNTIME
  "${VERILATOR_ROOT}/include/verilated.cpp"
  "${VERILATOR_ROOT}/include/verilated_vpi.cpp"
  "${VERILATOR_ROOT}/include/verilated_dpi.cpp"
  "${VERILATOR_ROOT}/include/verilated_threads.cpp")
foreach(_abyss_runtime IN LISTS ABYSS_VERILATOR_RUNTIME)
  if(NOT EXISTS "${_abyss_runtime}")
    message(FATAL_ERROR "Verilator runtime source not found: ${_abyss_runtime}")
  endif()
endforeach()

find_package(Threads REQUIRED)
add_library(abyss_cocotb_vpi UNKNOWN IMPORTED)
set_target_properties(abyss_cocotb_vpi PROPERTIES
  IMPORTED_LOCATION "${ABYSS_COCOTB_VPI}")

add_executable(abyss_verilator
  ${ABYSS_VERILATOR_SOURCES}
  ${ABYSS_VERILATOR_RUNTIME}
  "${COCOTB_VERILATOR_MAIN}")
target_include_directories(abyss_verilator PRIVATE
  "${ABYSS_VERILATOR_DIR}"
  "${VERILATOR_ROOT}/include"
  "${VERILATOR_ROOT}/include/vltstd")
target_compile_features(abyss_verilator PRIVATE cxx_std_17)
target_compile_definitions(abyss_verilator PRIVATE
  VERILATOR=1
  VM_COVERAGE=0
  VM_SC=0
  VM_TIMING=0
  VM_TRACE=0
  VM_TRACE_FST=0
  VM_TRACE_VCD=0
  VM_TRACE_SAIF=0)
if(CMAKE_CXX_COMPILER_ID MATCHES "GNU|Clang")
  target_compile_options(abyss_verilator PRIVATE -faligned-new)
endif()
target_link_libraries(abyss_verilator PRIVATE
  abyss_cocotb_vpi
  Threads::Threads
  ${CMAKE_DL_LIBS})
if(CMAKE_SYSTEM_NAME STREQUAL "Linux")
  target_link_libraries(abyss_verilator PRIVATE atomic)
endif()
set_target_properties(abyss_verilator PROPERTIES
  OUTPUT_NAME Vtop
  BUILD_RPATH "${COCOTB_LIBDIR}")

add_custom_target(abyss-sim DEPENDS abyss_verilator)

file(GLOB ABYSS_TEST_DIRS LIST_DIRECTORIES true
     "${CMAKE_CURRENT_SOURCE_DIR}/test/*")
list(SORT ABYSS_TEST_DIRS)
set(ABYSS_TEST_CASES)
set(ABYSS_KERNEL_TARGETS)
set(ABYSS_TEST_TARGETS)

foreach(_abyss_test_dir IN LISTS ABYSS_TEST_DIRS)
  if(NOT IS_DIRECTORY "${_abyss_test_dir}")
    continue()
  endif()
  if(NOT IS_DIRECTORY "${_abyss_test_dir}/src")
    continue()
  endif()
  get_filename_component(_abyss_case "${_abyss_test_dir}" NAME)
  set(_abyss_kernel_c "${_abyss_test_dir}/src/${_abyss_case}.c")
  set(_abyss_start_s "${_abyss_test_dir}/src/start.s")
  set(_abyss_test_py "${_abyss_test_dir}/test_${_abyss_case}.py")
  if(NOT EXISTS "${_abyss_kernel_c}"
     OR NOT EXISTS "${_abyss_start_s}"
     OR NOT EXISTS "${_abyss_test_py}")
    message(WARNING "Skipping incomplete test case: ${_abyss_case}")
    continue()
  endif()

  set(_abyss_case_build "${CMAKE_BINARY_DIR}/test/${_abyss_case}")
  file(MAKE_DIRECTORY "${_abyss_case_build}")
  set(_abyss_kernel_o "${_abyss_case_build}/${_abyss_case}.o")
  set(_abyss_kernel_s "${_abyss_case_build}/${_abyss_case}.s")
  set(_abyss_start_o "${_abyss_case_build}/start.o")
  set(_abyss_kernel_elf "${_abyss_case_build}/${_abyss_case}.elf")
  set(_abyss_kernel_bin "${_abyss_case_build}/${_abyss_case}.bin")

  set(_abyss_kernel_flags
    --target=abyss
    -O2
    -fno-pic
    -fno-delete-null-pointer-checks
    -fno-vectorize
    -fno-slp-vectorize
    -nostdlib
    "-I${CMAKE_CURRENT_SOURCE_DIR}/tools"
    "-I${CMAKE_CURRENT_SOURCE_DIR}/test/helpers")

  add_custom_command(
    OUTPUT "${_abyss_kernel_s}" "${_abyss_kernel_o}"
    COMMAND "${ABYSS_CLANG}" ${_abyss_kernel_flags}
            -S "${_abyss_kernel_c}" -o "${_abyss_kernel_s}"
    COMMAND "${ABYSS_CLANG}" ${_abyss_kernel_flags}
            -c "${_abyss_kernel_c}" -o "${_abyss_kernel_o}"
    DEPENDS "${_abyss_kernel_c}" ${ABYSS_KERNEL_HEADERS}
    COMMENT "Compiling Abyss kernel ${_abyss_case}"
    COMMAND_EXPAND_LISTS
    VERBATIM)
  add_custom_command(
    OUTPUT "${_abyss_start_o}"
    COMMAND "${ABYSS_LLVM_MC}" -arch=abyss -filetype=obj
            "${_abyss_start_s}" -o "${_abyss_start_o}"
    DEPENDS "${_abyss_start_s}"
    COMMENT "Assembling start stub for ${_abyss_case}"
    VERBATIM)
  add_custom_command(
    OUTPUT "${_abyss_kernel_elf}"
    COMMAND "${ABYSS_LD_LLD}" --image-base=0 -Ttext=0 -e _start
            -o "${_abyss_kernel_elf}" "${_abyss_start_o}" "${_abyss_kernel_o}"
    DEPENDS "${_abyss_start_o}" "${_abyss_kernel_o}"
    COMMENT "Linking Abyss kernel ${_abyss_case}"
    VERBATIM)
  add_custom_command(
    OUTPUT "${_abyss_kernel_bin}"
    COMMAND "${ABYSS_LLVM_OBJCOPY}" -O binary --only-section=.text
            "${_abyss_kernel_elf}" "${_abyss_kernel_bin}"
    DEPENDS "${_abyss_kernel_elf}"
    COMMENT "Extracting Abyss kernel ${_abyss_case}"
    VERBATIM)

  add_custom_target(abyss-kernel-${_abyss_case}
    DEPENDS "${_abyss_kernel_bin}" "${_abyss_kernel_s}")
  add_dependencies(abyss-kernel-${_abyss_case} abyss-toolchain)
  list(APPEND ABYSS_KERNEL_TARGETS abyss-kernel-${_abyss_case})

  set(_abyss_test_command
    "${ABYSS_PYTHON}" "${ABYSS_COCOTB_RUNNER}"
    --simulator "$<TARGET_FILE:abyss_verilator>"
    --case "${_abyss_case}"
    --binary-dir "${_abyss_case_build}"
    --output-dir "${_abyss_case_build}"
    --objcopy "${ABYSS_LLVM_OBJCOPY}")
  if(ABYSS_ENABLE_PROFILE)
    list(APPEND _abyss_test_command --profile)
  endif()
  add_test(NAME "${_abyss_case}"
           COMMAND ${_abyss_test_command})
  set_tests_properties("${_abyss_case}" PROPERTIES
    WORKING_DIRECTORY "${CMAKE_CURRENT_SOURCE_DIR}"
    FIXTURES_REQUIRED abyss-artifacts)

  add_custom_target(abyss-test-${_abyss_case}
    COMMAND ${_abyss_test_command}
    DEPENDS abyss-kernel-${_abyss_case} abyss_verilator
    COMMENT "Running Abyss test ${_abyss_case}"
    VERBATIM
    USES_TERMINAL)
  list(APPEND ABYSS_TEST_TARGETS abyss-test-${_abyss_case})
  list(APPEND ABYSS_TEST_CASES "${_abyss_case}")
endforeach()

if(NOT ABYSS_TEST_CASES)
  message(FATAL_ERROR "No complete Abyss test cases were found")
endif()

add_custom_target(abyss-tests-build
  DEPENDS ${ABYSS_KERNEL_TARGETS} abyss_verilator)
add_custom_target(abyss-all ALL
  DEPENDS abyss-tests-build)
add_custom_target(abyss-tests
  DEPENDS ${ABYSS_TEST_TARGETS}
  COMMENT "Running every Abyss cocotb test target")
add_custom_target(abyss-check
  COMMAND "${CMAKE_CTEST_COMMAND}"
          --test-dir "${CMAKE_BINARY_DIR}"
          --output-on-failure
          --parallel "${ABYSS_TEST_JOBS}"
  DEPENDS abyss-tests-build
  COMMENT "Building and running the Abyss CTest suite"
  USES_TERMINAL)

add_test(NAME abyss-build-artifacts
  COMMAND "${CMAKE_COMMAND}" --build "${CMAKE_BINARY_DIR}"
          --target abyss-tests-build)
set_tests_properties(abyss-build-artifacts PROPERTIES
  FIXTURES_SETUP abyss-artifacts
  WORKING_DIRECTORY "${CMAKE_BINARY_DIR}")

add_custom_target(abyss-static-analysis
  COMMAND "${ABYSS_PYTHON}" "${ABYSS_STATIC_SCRIPT}"
          --root "${CMAKE_CURRENT_SOURCE_DIR}"
          --clang "${ABYSS_CLANG}"
          --clang-tidy "${ABYSS_CLANG_TIDY}"
  DEPENDS abyss-toolchain
  COMMENT "Running Abyss Clang and clang-tidy"
  USES_TERMINAL)

add_custom_target(abyss-analysis-sources SOURCES ${ABYSS_C_SOURCES})

message(STATUS "Abyss test cases: ${ABYSS_TEST_CASES}")
message(STATUS "Abyss Verilator: ${ABYSS_VERILATOR} ${_abyss_verilator_semver}")
message(STATUS "Abyss Python: ${ABYSS_PYTHON}")
