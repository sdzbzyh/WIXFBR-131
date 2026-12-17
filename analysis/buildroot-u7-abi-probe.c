/* Tiny compile/link probe only. This target program is never executed here. */
volatile float u7_probe_left = 1.25f;
volatile float u7_probe_right = 2.5f;

int main(void)
{
    volatile float result = u7_probe_left + u7_probe_right;
    return result == 3.75f ? 0 : 1;
}
