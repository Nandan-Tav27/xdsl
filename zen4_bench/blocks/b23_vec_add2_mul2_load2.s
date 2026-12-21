vmovups ymm4, [rdi]
vmovups ymm5, [rdi+64]
vaddps ymm0, ymm4, ymm8
vaddps ymm1, ymm5, ymm8
vmulps ymm2, ymm4, ymm8
vmulps ymm3, ymm5, ymm8
