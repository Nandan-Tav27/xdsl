vmovups zmm0, [rdi]
vmovups zmm1, [rdi+64]
vmovups [rdi+512], zmm0
vmovups [rdi+576], zmm1
