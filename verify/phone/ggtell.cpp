// ggwave with a fixed length (https://github.com/ggerganov/ggwave, MIT licence, not part of this repository), unchanged.
//   ggtell LENGTH PROTOCOL < text > sound     sings; protocols 9, 10, 11: one tone at a time, normal, fast, fastest
//   ggtell LENGTH < sound                     listens, and prints every message found in hexadecimal digits
// Sound: 32 bit floats, 48,000 a second, one channel. Build it like ../sing/ggdec.cpp
#include "ggwave/ggwave.h"
#include <cstdio>
#include <cstdlib>
#include <vector>

int main(int argc, char **argv) {
  ggwave_setLogFile(nullptr);
  auto p = ggwave_getDefaultParameters();
  p.payloadLength = atoi(argv[1]);
  p.sampleFormatInp = p.sampleFormatOut = GGWAVE_SAMPLE_FORMAT_F32;
  auto g = ggwave_init(p);
  std::vector<char> in(4096);
  if (argc > 2) {
    auto id = (ggwave_ProtocolId)atoi(argv[2]);
    int n = fread(in.data(), 1, in.size(), stdin);
    std::vector<char> out(ggwave_encode(g, in.data(), n, id, 25, nullptr, 1));
    fwrite(out.data(), 1, ggwave_encode(g, in.data(), n, id, 25, out.data(), 0), stdout);
    return 0;
  }
  char out[512];
  for (size_t n; (n = fread(in.data(), 1, in.size(), stdin)) > 0;) {
    for (size_t i = n; i < in.size(); i++) in[i] = 0;
    int k = ggwave_decode(g, in.data(), in.size(), out);
    for (int i = 0; i < k; i++) printf("%02x", (unsigned char)out[i]);
    if (k > 0) printf("\n");
  }
}
