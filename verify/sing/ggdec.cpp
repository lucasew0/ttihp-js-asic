// The judge's command line: ggwave (https://github.com/ggerganov/ggwave, MIT licence, not part of this repository), unchanged.
//   ggdec < sound      32 bit floats, 48,000 a second, one channel; prints every message found, in hexadecimal digits
// Build: g++ -O2 -I ggwave/include -I ggwave/src ggdec.cpp ggwave/src/ggwave.cpp -o ggdec     (ggwave 0.4.3, for example from its package on PyPI)
#include "ggwave/ggwave.h"
#include <cstdio>
#include <vector>

int main() {
  ggwave_setLogFile(nullptr);
  auto p = ggwave_getDefaultParameters();
  p.sampleFormatInp = p.sampleFormatOut = GGWAVE_SAMPLE_FORMAT_F32;
  auto g = ggwave_init(p);
  std::vector<char> in(4096);
  char out[512];
  for (size_t n; (n = fread(in.data(), 1, in.size(), stdin)) > 0;) {
    for (size_t i = n; i < in.size(); i++) in[i] = 0;
    int k = ggwave_decode(g, in.data(), in.size(), out);
    for (int i = 0; i < k; i++) printf("%02x", (unsigned char)out[i]);
    if (k > 0) printf("\n");
  }
}
