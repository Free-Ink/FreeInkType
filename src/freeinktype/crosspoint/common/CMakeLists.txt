cmake_minimum_required(VERSION 3.16)
project(FreeInkNeural LANGUAGES C)

add_library(FreeInkNeural STATIC
  src/FreeInkNeural.c
  src/coverage.c
  src/field.c
  src/gpos_shaper.c
  src/han/decode.c
  src/han/infer.c
  src/han/ribbon.c
  src/han/scan.c
  src/hangul.c
  src/pack.c
)
target_include_directories(FreeInkNeural PUBLIC include PRIVATE src)
target_compile_features(FreeInkNeural PUBLIC c_std_11)
