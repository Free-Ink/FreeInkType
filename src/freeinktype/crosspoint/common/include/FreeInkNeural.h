#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Family IDs also index the kerning and advance tables. Keep the order stable.
enum {
  FIN_ATKINSON,
  FIN_INTER,
  FIN_NOTO_SANS,
  FIN_ALEF,
  FIN_IBM_PLEX_SANS,
  FIN_LITERATA,
  FIN_BITTER,
  FIN_MERRIWEATHER,
  FIN_ALEGREYA,
  FIN_GENTIUM,
  FIN_FAMILY_COUNT
};

enum { FIN_DEFAULT, FIN_TRADITIONAL, FIN_HONG_KONG, FIN_JAPANESE, FIN_KOREAN };
enum { FIN_PACK_HEADER = 32, FIN_PACK_LIMIT = 128 * 1024 };

// Read-only views into aligned flash or another immutable buffer. Initialize with fin_pack_open.
typedef struct {
  const uint8_t *weight, *range;
  const uint16_t *bounds, *tree;
  uint32_t multiplier;
  uint32_t spans, groups;
  uint16_t frames;
  uint8_t seed;
  bool installed;
} FinWeights;
typedef struct {
  const uint8_t* blob;
  size_t length;
  uint8_t kern_step;
  uint8_t anchor_step;
  uint8_t num_fonts;
  uint16_t num_classes;     /* sorted u16 cp -> (u8 lcls, u8 rcls) */
  uint16_t num_cls_pairs;   /* per-font (u8 lcls, u8 rcls, i8 dx_q) = 3 B */
  uint16_t num_exact_pairs; /* sorted (u16 left, u16 right, i16 dx_em) = 6 B */
  uint16_t num_anchors;     /* sorted (u16 cp, i8 tx, ty, bx, by, u8 flags, pad) = 8 B */
  const uint8_t* class_map;
  const uint8_t* font_cls; /* num_fonts * 4 B: u16 start, u16 count */
  const uint8_t* cls_pairs;
  const uint8_t* exact_pairs;
  const uint8_t* anchors;
} FinPairs;

typedef struct {
  FinWeights projection;
  FinPairs pairs;
  uint32_t checksum;
  uint16_t spaces[4];
  uint8_t styles, serif;
} FinPack;

// Pass at least FIN_PACK_HEADER bytes and the full file size. The full check also verifies the checksum.
// Keep data alive through the last use of its pack, including sizing and drawing.
bool fin_pack_header(const uint8_t* header, size_t fileSize, uint32_t* checksum);
// Payload is 4-byte aligned, starts at byte 16 and remains immutable. Size is the whole file size.
bool fin_pack_bind(FinPack* pack, const uint8_t* header, const uint8_t* payload, size_t size);
bool fin_pack_open(FinPack* pack, const uint8_t* data, size_t size);

enum { FIN_BOLD = 1, FIN_ITALIC = 2, FIN_MONO = 4 };
typedef struct {
  uint8_t family;
  uint8_t pixels;  // Target em size. The reader uses 17 to 46 pixels.
  uint8_t flags;
  uint8_t region;
  const FinPack* pack;  // Optional family. Shared scripts always use the built-in model.
} FinFace;

typedef struct {
  int16_t left, top;  // Pixels from the baseline. Positive y is down.
  uint16_t width, height;
} FinBounds;

// One shared workspace for all families. Initialize once before concurrent readers
// start. Serialize bounds and drawing calls. No filesystem or allocation is used.
bool fin_open(void);
bool fin_covers(uint32_t scalar);
bool fin_face_covers(FinFace face, uint32_t scalar);
// True only if the requested family includes this substitution in all native styles.
bool fin_ligature(FinFace face, uint32_t replacement);

// Uniform units of 1/1000 em. A missing glyph returns -1 from fin_advance.
int fin_advance(FinFace face, uint32_t scalar);
int fin_kern(FinFace face, uint32_t left, uint32_t right);
bool fin_anchor(uint32_t base, uint32_t mark, int* dx, int* dy);

// A shape is reused if the preceding request had the same face and character.
// Draw returns the packed byte count, or -1 for a missing glyph or short buffer.
// Each byte contains four pixels from the high bits down (0 clear, 3 ink). No row padding.
bool fin_bounds(FinFace face, uint32_t scalar, FinBounds* box);
int fin_draw(FinFace face, uint32_t scalar, uint8_t* out, size_t capacity);

#ifdef __cplusplus
}
#endif
