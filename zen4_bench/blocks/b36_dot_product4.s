vmovups zmm4, [rdi]
vmovups zmm5, [rdi+64]
vmovups zmm6, [rdi+128]
vmovups zmm7, [rdi+192]
vfmadd231ps zmm0, zmm4, zmm8
vfmadd231ps zmm1, zmm5, zmm8
vfmadd231ps zmm2, zmm6, zmm8
vfmadd231ps zmm3, zmm7, zmm8
