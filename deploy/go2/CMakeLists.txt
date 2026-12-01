# ePIC fURY build of Unitree's Go2 deploy controller (go2_ctrl).
#
# Compiles the UNCHANGED upstream sources from external/unitree_rl_lab/deploy (commit 4960b84) out of source.
# Same flags/libraries as external/unitree_rl_lab/deploy/robots/go2/CMakeLists.txt, with one difference:
#   upstream links thirdparty/onnxruntime-linux-x64-1.22.0/lib/libonnxruntime.so, but the repo only ships
#   libonnxruntime.so.1.22.0 (+ .so.1 symlink), so the upstream build fails with
#   "No rule to make target .../libonnxruntime.so". We link the versioned file instead (see experiments/NOTES.md).
#
# Build (from the repo root):
#   cmake -S deploy/go2 -B deploy/go2/build -DCMAKE_BUILD_TYPE=Release && cmake --build deploy/go2/build -j
# The binary deploy/go2/build/go2_ctrl reads deploy/go2/config/config.yaml (param.h: <bin>/../config).
#
# ePIC fURY additions (upstream files still unchanged):
#   - deploy/go2/include is searched FIRST, so include/FSM/State_RLBase.h (our copy + per-step CSV logging,
#     see include/epic_csv_logger.h) replaces the upstream header of the same name.
#   - go2_golden (tools/golden.cpp): golden-test harness that runs the controller's observation/ONNX/action code
#     on states recorded in Isaac Lab (checklist row 6). Not needed on the robot.
#   - ORT_DIR can be overridden (-DORT_DIR=...) for the aarch64 robot build (scripts/build_robot_bundle.sh).

cmake_minimum_required(VERSION 3.18)  # find_library(... REQUIRED)
project(go2_controller CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
if(NOT CMAKE_BUILD_TYPE)
  set(CMAKE_BUILD_TYPE Release)
endif()

get_filename_component(URL_DEPLOY "${CMAKE_CURRENT_SOURCE_DIR}/../../external/unitree_rl_lab/deploy" ABSOLUTE)
set(GO2_SRC "${URL_DEPLOY}/robots/go2")
set(ORT_DIR "${URL_DEPLOY}/thirdparty/onnxruntime-linux-x64-1.22.0" CACHE PATH "onnxruntime 1.22.0 folder")
if(NOT EXISTS "${GO2_SRC}/main.cpp")
  message(FATAL_ERROR "unitree_rl_lab deploy sources not found at ${URL_DEPLOY} (clone external/unitree_rl_lab first)")
endif()

find_package(Boost REQUIRED COMPONENTS program_options)
find_package(yaml-cpp REQUIRED)

include_directories(
  ${CMAKE_CURRENT_SOURCE_DIR}/include   # ePIC fURY: must stay first (overrides FSM/State_RLBase.h)
  /usr/include/eigen3
  /usr/local/include/ddscxx             # dds (installed by unitree_sdk2)
  /usr/local/include/iceoryx/v2.0.2     # dds
  ${GO2_SRC}/include
  ${ORT_DIR}/include
  ${URL_DEPLOY}/include
)

# upstream links the static libboost_program_options.a / libyaml-cpp.a; fall back to the shared
# libraries if a distro does not ship the .a files
find_library(PO_LIB NAMES libboost_program_options.a boost_program_options REQUIRED)
find_library(YAML_LIB NAMES libyaml-cpp.a yaml-cpp REQUIRED)
message(STATUS "program_options: ${PO_LIB}  yaml-cpp: ${YAML_LIB}")

link_libraries(
  unitree_sdk2 ddsc ddscxx rt pthread   # dds
  ${PO_LIB} ${YAML_LIB} fmt
  ${ORT_DIR}/lib/libonnxruntime.so.1.22.0
)

file(GLOB_RECURSE ADD_SRC_LIST ${GO2_SRC}/src/*.cpp)
add_library(${PROJECT_NAME}_lib ${ADD_SRC_LIST})
link_libraries(${PROJECT_NAME}_lib)

add_executable(go2_ctrl ${GO2_SRC}/main.cpp)
set_target_properties(go2_ctrl PROPERTIES BUILD_RPATH "${ORT_DIR}/lib")

add_executable(go2_golden ${CMAKE_CURRENT_SOURCE_DIR}/tools/golden.cpp)
set_target_properties(go2_golden PROPERTIES BUILD_RPATH "${ORT_DIR}/lib")

# ePIC fURY: sim-to-sim monitor (subscribes to unitree_mujoco on lo only, never publishes). Not needed on the robot.
add_executable(go2_sim_monitor ${CMAKE_CURRENT_SOURCE_DIR}/tools/sim_monitor.cpp)
