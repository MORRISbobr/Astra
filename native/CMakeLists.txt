cmake_minimum_required(VERSION 3.20)
project(signal_spiel LANGUAGES CXX)
set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_POSITION_INDEPENDENT_CODE ON)
set(BUILD_TESTING OFF CACHE BOOL "" FORCE)
set(ABSL_PROPAGATE_CXX_STD ON)
# Keep compiler diagnostics useful while omitting personal build paths from binaries.
if(MSVC)
  file(TO_NATIVE_PATH "${SPIEL}" SPIEL_PATH)
  file(TO_NATIVE_PATH "${HLE}" HLE_PATH)
  file(TO_NATIVE_PATH "${CMAKE_CURRENT_SOURCE_DIR}" BRIDGE_PATH)
  add_compile_options(/experimental:deterministic "/pathmap:${SPIEL_PATH}=open_spiel"
    "/pathmap:${HLE_PATH}=hle" "/pathmap:${BRIDGE_PATH}=native")
else()
  add_compile_options("-ffile-prefix-map=${SPIEL}=open_spiel"
    "-ffile-prefix-map=${HLE}=hle" "-ffile-prefix-map=${CMAKE_CURRENT_SOURCE_DIR}=native")
endif()
if(EMSCRIPTEN)
  add_compile_options(-fexceptions -Wno-deprecated-declarations)
elseif(MSVC)
  set(CMAKE_MSVC_RUNTIME_LIBRARY "MultiThreaded$<$<CONFIG:Debug>:Debug>")
  set(ABSL_MSVC_STATIC_RUNTIME ON CACHE BOOL "" FORCE)
  add_compile_options(/bigobj /utf-8 /EHsc)
  add_compile_definitions(NOMINMAX _CRT_SECURE_NO_WARNINGS)
endif()
add_subdirectory("${SPIEL}/abseil-cpp" absl EXCLUDE_FROM_ALL)
# Compile the original OpenSpiel implementation, including its optional HLE game.
# Use the same sources as open_spiel/CMakeLists.txt, without unrelated games.
file(GLOB HLE_CC CONFIGURE_DEPENDS "${HLE}/hanabi_lib/*.cc")
list(FILTER HLE_CC EXCLUDE REGEX ".*test.*\\.cc$")
set(SOURCES bridge.cc
  ${SPIEL}/action_view.cc ${SPIEL}/canonical_game_strings.cc
  ${SPIEL}/game_parameters.cc ${SPIEL}/matrix_game.cc
  ${SPIEL}/observer.cc ${SPIEL}/policy.cc
  ${SPIEL}/simultaneous_move_game.cc ${SPIEL}/spiel.cc
  ${SPIEL}/spiel_bots.cc ${SPIEL}/spiel_utils.cc
  ${SPIEL}/tensor_game.cc ${SPIEL}/utils/status.cc
  ${SPIEL}/utils/usage_logging.cc ${SPIEL}/games/hanabi/hanabi.cc
  ${HLE_CC})
if(EMSCRIPTEN)
  add_executable(signal_spiel ${SOURCES})
  set_target_properties(signal_spiel PROPERTIES SUFFIX ".mjs")
  target_link_options(signal_spiel PRIVATE --no-entry -fexceptions
    -sMODULARIZE=1 -sEXPORT_ES6=1 -sENVIRONMENT=web,worker,node
    -sALLOW_MEMORY_GROWTH=1 -sFILESYSTEM=0 -sSTACK_SIZE=2097152
    -sEXPORTED_FUNCTIONS=_os_create,_os_free,_os_player,_os_actions,_os_observe,_os_apply,_os_score,_os_error,_malloc,_free
    -sEXPORTED_RUNTIME_METHODS=HEAPU8,HEAP32,HEAPF64,UTF8ToString)
else()
  add_library(signal_spiel SHARED ${SOURCES})
endif()
target_include_directories(signal_spiel PRIVATE
  "${SPIEL}/.." "${SPIEL}" "${SPIEL}/json/include"
  "${SPIEL}/abseil-cpp" "${HLE}")
target_link_libraries(signal_spiel PRIVATE absl::algorithm absl::flat_hash_map
  absl::optional absl::random_random absl::str_format absl::strings absl::time)
if(MSVC)
  # HLE uses these standard headers transitively on other compilers.
  target_compile_options(signal_spiel PRIVATE /FInumeric /FIcstdint /FIfunctional)
else()
  target_compile_options(signal_spiel PRIVATE "SHELL:-include numeric" "SHELL:-include cstdint" "SHELL:-include functional")
endif()
set_target_properties(signal_spiel PROPERTIES PREFIX "")
install(TARGETS signal_spiel RUNTIME DESTINATION . LIBRARY DESTINATION .)
if(EMSCRIPTEN)
  install(FILES "${CMAKE_CURRENT_BINARY_DIR}/signal_spiel.wasm" DESTINATION .)
endif()
