// Takes the place of stdafx.h of powzix/ooz: the same words without Windows. Part of kraken.cpp here, under the same licence (GPL-3.0-or-later).
#pragma once
#include <assert.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef uint8_t byte;
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef uint64_t uint64;
typedef int16_t int16;
typedef int32_t int32;
typedef int64_t int64;
typedef unsigned int uint;

#undef __forceinline
#define __forceinline inline __attribute__((always_inline))

#if (defined(__x86_64__) || defined(__i386__)) && !defined(OOZ_PLAIN)
#include <x86intrin.h>
#else
// the few SSE2 words kraken.cpp uses, written out for processors that have none (Apple chips); OOZ_PLAIN takes them on a PC too, for the tests
struct __m128i { uint8 b[16]; };
typedef __m128i __m128;
typedef uint64 __m64;
#define _MM_HINT_T0 0
#define _mm_prefetch(at, hint) __builtin_prefetch(at)
#define EACH for (int i = 0; i < 16; i++)
static inline __m128i _mm_loadu_si128(const __m128i *p) { __m128i r; memcpy(&r, p, 16); return r; }
static inline void _mm_storeu_si128(__m128i *p, __m128i a) { memcpy(p, &a, 16); }
static inline __m128i _mm_loadl_epi64(const __m128i *p) { __m128i r = {{0}}; memcpy(&r, p, 8); return r; }
static inline void _mm_storel_epi64(__m128i *p, __m128i a) { memcpy(p, &a, 8); }
static inline void _mm_storeh_pi(__m64 *p, __m128i a) { memcpy(p, a.b + 8, 8); }
static inline __m128i _mm_castsi128_ps(__m128i a) { return a; }
static inline __m128i _mm_set1_epi8(int v) { __m128i r; memset(&r, v, 16); return r; }
static inline __m128i _mm_set1_epi32(int v) { __m128i r; for (int i = 0; i < 4; i++) memcpy(r.b + 4 * i, &v, 4); return r; }
static inline __m128i _mm_add_epi8(__m128i a, __m128i b) { EACH a.b[i] += b.b[i]; return a; }
static inline __m128i _mm_sub_epi8(__m128i a, __m128i b) { EACH a.b[i] -= b.b[i]; return a; }
static inline __m128i _mm_and_si128(__m128i a, __m128i b) { EACH a.b[i] &= b.b[i]; return a; }
static inline __m128i _mm_xor_si128(__m128i a, __m128i b) { EACH a.b[i] ^= b.b[i]; return a; }
static inline __m128i _mm_max_epu8(__m128i a, __m128i b) { EACH if (b.b[i] > a.b[i]) a.b[i] = b.b[i]; return a; }
static inline __m128i _mm_cmpeq_epi8(__m128i a, __m128i b) { EACH a.b[i] = a.b[i] == b.b[i] ? 255 : 0; return a; }
static inline int _mm_movemask_epi8(__m128i a) { int r = 0; EACH r |= (a.b[i] >> 7) << i; return r; }
static inline __m128i _mm_slli_si128(__m128i a, int n) { __m128i r; EACH r.b[i] = i < n ? 0 : a.b[i - n]; return r; }
static inline __m128i _mm_srli_epi16(__m128i a, int n) { for (int i = 0; i < 16; i += 2) { uint16 v; memcpy(&v, a.b + i, 2); v >>= n; memcpy(a.b + i, &v, 2); } return a; }
static inline __m128i _mm_unpacklo_epi8(__m128i a, __m128i b) { __m128i r; EACH r.b[i] = i & 1 ? b.b[i / 2] : a.b[i / 2]; return r; }
static inline __m128i _mm_unpackhi_epi8(__m128i a, __m128i b) { __m128i r; EACH r.b[i] = i & 1 ? b.b[8 + i / 2] : a.b[8 + i / 2]; return r; }
static inline __m128i _mm_shuffle_epi32(__m128i a, int k) { __m128i r; for (int i = 0; i < 4; i++) memcpy(r.b + 4 * i, a.b + 4 * (k >> 2 * i & 3), 4); return r; }
#undef EACH
#endif

static inline unsigned char ooz_reverse(uint32 *at, uint32 x) { if (!x) return 0; *at = 31 - __builtin_clz(x); return 1; }
static inline unsigned char ooz_forward(uint32 *at, uint32 x) { if (!x) return 0; *at = __builtin_ctz(x); return 1; }
static inline uint32 ooz_rotl(uint32 x, int n) { return x << (n & 31) | x >> (-n & 31); }
#undef _BitScanReverse
#undef _BitScanForward
#undef _byteswap_ushort
#undef _byteswap_ulong
#undef _byteswap_uint64
#undef _rotl
#define _BitScanReverse ooz_reverse
#define _BitScanForward ooz_forward
#define _byteswap_ushort __builtin_bswap16
#define _byteswap_ulong __builtin_bswap32
#define _byteswap_uint64 __builtin_bswap64
#define _rotl ooz_rotl
