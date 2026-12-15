---
title: "Glossary"
description: "Use Veles terminology consistently."
sidebar:
  order: 2
---

**Arsenal plugin**  
An optional runtime capability. Multiple arsenal packages can be selected.

**Build plan**  
The normalized, validated description of selected sources, tools, generators, hooks, transforms, and outputs.

**Core format**  
The artifact produced before output packaging: EXE, DLL, or shellcode.

**Decoded payload type**  
The format delivered to the processor after the runtime pipeline: PE or shellcode. Configured by `build.payload_type`.

**Delivery plugin**  
The package that supplies encoded payload bytes to the runtime fetch stage.

**Generator**  
A declared build-time callback that produces files under the isolated build directory.

**Hook**  
A plugin callback executed after a successful core runtime stage.

**HookContext**  
Borrowed runtime data exposed to hooks, including the instance and stage-dependent buffer, entry-point, and mapped-region fields.

**Instance value**  
A bounded byte value packed into the artifact for runtime lookup.

**Injection plugin**  
The runtime implementation that invokes the processor-provided entry point.

**Output plugin**  
The package that accepts a compatible core artifact and publishes or wraps it.

**Pipeline stage**  
A paired build-time encoder and runtime decoder. Encoders run in profile order; decoders run in reverse.

**Presence macro**  
A generated `VELES_PLUGIN_<CATEGORY>_<NAME>` definition used for optional source-level relationships.

**Processor plugin**  
The package that maps or prepares a decoded payload and returns an entry point and optional mapped region.

**Provider**  
A trusted package that converts a compatible PE intermediate into shellcode. Providers are separate from output plugins.

**Schema owner**  
The core or selected plugin that declares a configuration field, CLI flag, and any projected C definitions.

**Transform**  
An ordered artifact operation applied after native compilation, such as provider conversion or output wrapping.
