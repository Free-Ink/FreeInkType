#pragma once
#include "field.h"

// Optional contrast control for regional Han forms.
enum { FIELD_SERIF = 8 };

typedef struct {
  Field parts[3];
  int origin[3][2];  // baseline coordinates in 1/4096 em
  unsigned count;
} Composition;

typedef struct {
  uint8_t tiles[4096];
  uint32_t prefix[97];
} EdgeWorkspace;

int field_base(const FieldModel* model, uint32_t input);
int field_layout(const FieldModel* model, uint32_t input, Composition* comp, int pixels, unsigned flags,
                 Region* bounds);
int field_render(const Composition* comp, const Region* box, int pixels, unsigned flags, uint8_t* out, size_t capacity,
                 EdgeWorkspace* work);
