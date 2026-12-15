.data
	id DWORD 000h
	jmptofake QWORD 00000000h

.code 

	setup PROC
	mov id, 10h
		mov id, 000h
        sub rax, 1
		mov id, ecx
        add rax, 1
		mov jmptofake, 00000000h
        xor rax, 0
		mov jmptofake, rdx
		ret
	setup ENDP

	executioner PROC
		mov r10, rcx
        add r11d, 1
		mov eax, id
        sub r11d, 1
		jmp jmptofake
		ret
	executioner ENDP

	executioner_direct PROC
		mov r10, rcx
		mov eax, id
		syscall
		ret
	executioner_direct ENDP
end
