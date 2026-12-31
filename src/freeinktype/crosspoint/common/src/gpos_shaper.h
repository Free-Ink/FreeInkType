#ifndef FREEINK_GPOS_SHAPER_H
#define FREEINK_GPOS_SHAPER_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#include "FreeInkNeural.h"
typedef FinPairs GposTable;

enum { GPOS_ANCHOR_IS_MARK = 1, GPOS_ANCHOR_BOTTOM = 2 };

/* Validate and open a GPOS v2 binary blob in place (no heap). Returns 1 on success. */
int gpos_open(GposTable* g, const uint8_t* blob, size_t length);

/* Return horizontal kerning adjustment in em units for (font_id, left_cp, right_cp).
 * Checks exact BMP pair table first (Hebrew/Kana), then per-font class-pair table. */
int gpos_kern(const GposTable* g, uint8_t font_id, uint32_t left_cp, uint32_t right_cp);

/* Compute (dx_em, dy_em) offset to position mark_cp relative to base_cp origin. */
int gpos_mark_offset(const GposTable* g, uint32_t base_cp, uint32_t mark_cp, int* dx_em, int* dy_em);

#ifdef __cplusplus
}
#endif

#endif
