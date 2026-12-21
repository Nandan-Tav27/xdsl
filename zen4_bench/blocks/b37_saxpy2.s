vmovups zmm4, [rdi]
vmovups zmm5, [rdi+256]
vfmadd231ps zmm5, zmm4, zmm8
vmovups [rdi+256], zmm5
vmovups zmm6, [rdi+64]
vmovups zmm7, [rdi+320]
vfmadd231ps zmm7, zmm6, zmm8
vmovups [rdi+320], zmm7
