# Region file reference

The region file selects storage that should retain a big-endian representation in a little-endian build. Its tokens are case-sensitive.

```text
default big|little
global SYMBOL
little SYMBOL
func SYMBOL
func-little SYMBOL
little-type SUBSTRING
```

Use one directive per line with two whitespace-separated tokens. Leading and trailing whitespace, empty lines and lines beginning with `#` are ignored. `SYMBOL` is an exact LLVM IR global or function name without `@`, and `SUBSTRING` is a literal fragment of an LLVM IR structure name. Neither token can contain whitespace. Duplicate names within a directive have no additional effect. The last valid `default` wins. The parser reads only the first two tokens, ignores malformed or unknown directives, and silently uses an empty rule set if the file cannot be opened. Check that the intended file is readable and check rule spelling before building. `VBE_STRICT` governs mixed-pointer diagnostics rather than region-file validation.

## Directives

| Directive | Effect |
| --- | --- |
| `default big` or `default little` | Fallback for accesses without stronger evidence. The built-in default is `little`. |
| `global SYMBOL` | Adds big-endian evidence for storage associated with this global and permits initializer encoding for an eligible writable scalar. The legacy `__vbe_` global prefix also adds big-endian evidence. |
| `little SYMBOL` | Assigns host order to the global. It takes precedence over `global` and the legacy prefix for that symbol. |
| `func SYMBOL` | Adds big-endian evidence when local address tracing reaches a pointer argument. Other accesses in the function follow the usual rules. |
| `func-little SYMBOL` | Skips conversions and mixed-pointer diagnostics for accesses in the named function. It takes precedence over `func` for the same name. Module-level global initializer encoding is separate. |
| `little-type SUBSTRING` | Adds host-order evidence when the traced `getelementptr` has a named LLVM structure as its source element type and the name contains the substring. |

The complete rule file in the [telemetry example](../examples/telemetry/telemetry.regions) selects two wire objects and keeps unmarked host state little-endian:

```text
default little
global telemetry_request
global telemetry_reply
```

The following entries illustrate host-order exceptions. Replace the names and the type substring with names verified in the IR of the application being ported:

```text
little host_increment
func-little host_adapter
little-type struct.HostConfig
```

`little-type struct.HostConfig` can also match `struct.HostConfigShadow`. The case-sensitive match treats anchors, regular expression operators and wildcards as literal characters. Check the emitted IR before adopting a substring, especially when several translated headers introduce similarly named types. The matcher examines encountered `getelementptr` instructions and constant expressions with a structure source type. Byte-address expressions and alias paths outside the local trace may provide no named structure.

## Precedence and traces

Access classification first exempts functions named by `func-little`. The pass then walks the address within the current LLVM function, including supported casts, `getelementptr`, selected loads and pointer spills, and alternatives joined by `select` or `phi`. At an encountered `getelementptr`, a packed structure source type supplies big-endian evidence and a matching type name supplies host-order evidence. Packedness is a heuristic about representation. Check any host-order packed records explicitly.

Once the trace is available, VBE diagnoses a detected disagreement between known alternatives. It then resolves the merged evidence in this order:

1. Host-order evidence from `little` or `little-type`.
2. A constant global without an explicit `global` directive. Its stored value is treated as a host-order constant.
3. Explicit big-endian evidence from `global`, the legacy `__vbe_` prefix or a pointer argument selected by `func`.
4. A traced packed structure source type.
5. The configured default.

For example, a marked packed global stays host order if `little` also names it. `little-type` is examined only when classifying accesses. Global initialization uses separate logic for eligible writable scalar initializers, with `little` taking precedence over explicit big-endian markers and the default. Leaving an object big endian while marking an accessing function `func-little` can make the accesses disagree with the object's storage. Reserve function exemptions for code whose affected accesses should all use host order.

The trace is local and bounded. For a known mixed-order join, see [diagnosing mixed pointer origins](usage.md#diagnosing-mixed-pointer-origins) for ways to preserve the correct representation on both branches.
