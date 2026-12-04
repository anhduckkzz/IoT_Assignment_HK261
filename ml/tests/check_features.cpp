// Cross-checks the firmware feature formulas against ml/src/common.py (runs on a PC, no board needed).
// The formulas are copied from firmware/src/anomaly_detector.cpp (compute_features).
// Input per window: 12 temperature values, 12 humidity values, 12 light values (one window per line group).
#include <cmath>
#include <cstdio>
static const int WINDOW = 12;
static float std_pop(const float *x, int n) {
	float m = 0; for (int i = 0; i < n; i++) m += x[i]; m /= n;
	float v = 0; for (int i = 0; i < n; i++) v += (x[i] - m) * (x[i] - m);
	return sqrtf(v / n);
}
int main() {
	float T[WINDOW], H[WINDOW], L[WINDOW];
	while (true) {
		for (int i = 0; i < WINDOW; i++) if (scanf("%f %f %f", &T[i], &H[i], &L[i]) != 3) return 0;
		int k = WINDOW - 1;
		float f[6] = {T[k], H[k], L[k], T[k] - T[0], std_pop(T, WINDOW), std_pop(H, WINDOW)};
		for (int i = 0; i < 6; i++) printf("%.5f ", f[i]);
		printf("\n");
	}
}
