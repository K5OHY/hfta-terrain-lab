/* Whether this chip can run the copy of the engine built for newer Intel and AMD chips (AVX2, FMA: about 2013 and later). */
__attribute__((visibility("default"))) int newer(void) {
#if defined(__x86_64__)
  __builtin_cpu_init();
  return __builtin_cpu_supports("avx2") && __builtin_cpu_supports("fma") && __builtin_cpu_supports("bmi") && __builtin_cpu_supports("bmi2");
#else
  return 0;
#endif
}
