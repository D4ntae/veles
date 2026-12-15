.code

PUBLIC __chkstk
PUBLIC __chkstk_ms

; Stack probe for large frames.
; rax = bytes to allocate (set by the compiler before the call).
; Probes every 4 KB page between rsp and rsp-rax so the OS can grow the stack.
; Does NOT modify rsp — the compiler emits "sub rsp, rax" after this returns.

__chkstk PROC
    push    rcx
    push    rax
    cmp     rax, 1000h
    lea     rcx, [rsp + 18h]        ; caller rsp (before call + 2 pushes = 3 * 8)
    jb      short cs_last
cs_loop:
    sub     rcx, 1000h
    test    DWORD PTR [rcx], eax    ; probe: memory as first operand (TEST r/m, r)
    sub     rax, 1000h
    cmp     rax, 1000h
    ja      short cs_loop
cs_last:
    sub     rcx, rax
    test    DWORD PTR [rcx], eax    ; probe final page
    pop     rax
    pop     rcx
    ret
__chkstk ENDP

__chkstk_ms PROC
    jmp     __chkstk
__chkstk_ms ENDP

end
