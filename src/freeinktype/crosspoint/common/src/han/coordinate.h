#include "motion.h"
static int coord(SNStream* s, unsigned row, unsigned state, int guess) {
  int mode = (motions[state][0] & 255) >> 5;
  int bias = motions[state][1];
  if (mode > 0 && mode < 6) {
    unsigned step = mode - 1;
    unsigned code = sn_category(s, row);
    unsigned extra = sn_tail(s, step);
    return guess + bias + (int)((code << step) + extra);
  }
  unsigned flat = mode == 6 ? 1 : mode == 7 ? 2 : (motion_extra[state >> 3] >> (state & 7)) & 1 ? 3 : 0;
  unsigned label = sn_category(s, row);
  unsigned val = label;
  if (label > flat) {
    unsigned count = (label - flat - 1) >> 1;
    unsigned low = sn_tail(s, count);
    val = flat + 2 * ((1u << count) + low) - ((label - flat) & 1u);
  }
  return guess + bias + (val & 1 ? -(int)((val + 1) / 2) : (int)(val / 2));
}

static int move_base(unsigned state, const SNOp* prev, const SNOp* op, unsigned j, unsigned end) {
  const unsigned type = motions[state][0] & 31;
  if (!type) return 100;
  unsigned a = j & 1;
  if (type == 3 || type == 4) {
    if (prev->v[0] == 0 || prev->v[0] == 99) return 100;
    unsigned start = type == 3 ? 3 : 1 + 2 * sn_points(prev->v[0]);
    return prev->v[start + a];
  }
  int first = j >= 2 ? op->v[3 + a] : 100;
  if (type == 1 || type == 9) {
    int prior = j >= end - 2 ? first : j >= 2 ? op->v[j + 1] : 100;
    return type == 1 ? prior : 2 * prior - first;
  }
  int tip = j >= 2 && j < end - 2 ? op->v[end + 1 + a] : 100;
  switch (type) {
    case 12:
      return tip;
    case 13:
      return (first + tip) >> 1;
    case 14:
      return (first * 3 + tip) >> 2;
    case 15:
      return (first + 3 * tip) >> 2;
    case 16:
      return (first + 7 * tip) >> 3;
    case 17:
      return (7 * first + tip) >> 3;
    case 18:
      return (first + 2 * tip) / 3;
    case 19:
      return (first * 2 + tip) / 3;
    default:
      return 100;
  }
}
