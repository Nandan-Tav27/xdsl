add rax, rdx
add rbx, rdx
add rcx, rdx
add rsi, rdx
imul r10, rdx, 3
mov r8, [rdi]
mov r9, [rdi+64]
mov [rdi+128], r11
vaddps ymm0, ymm4, ymm8
vaddps ymm1, ymm5, ymm8
vmulps ymm2, ymm4, ymm8
vmulps ymm3, ymm5, ymm8
