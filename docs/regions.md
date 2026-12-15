# Region file reference

The region file selects storage that should retain a big-endian representation in a little-endian build. Its tokens are case-sensitive.

```text
default big|little
global SYMBOL
little SYMBOL
func SYMBOL
func-little SYMBOL
little-type SUBSTRING
little-type-exact TYPE_NAME
```

Use one directive per line with two whitespace-separated tokens. Leading and trailing whitespace, empty lines and lines beginning with `#` are ignored. An inline comment after a rule begins with a separate `#` token. `SYMBOL` is an exact LLVM IR global or function name without `@`. `TYPE_NAME` is an entire LLVM IR structure name without `%`, and `SUBSTRING` is a literal fragment of that name. Rule arguments cannot contain whitespace. Repeated identical rules have no additional effect. The last valid `default` wins.

The plugin warns about missing configuration, unreadable files, unknown directives and malformed lines. Warning mode skips invalid directives and retains the recognized prefix of a rule with unexpected trailing tokens. If the file cannot be opened, the built-in fallback is an empty rule set and `default little`. With `VBE_STRICT=1` these diagnostics fail the build. The optional [build-wide symbol check](usage.md#check-rule-names-across-translation-units) detects exact global or function rules whose definitions are absent from the supplied IR modules.

## Directives

| Directive | Effect |
| --- | --- |
| `default big` or `default little` | Fallback for accesses without stronger evidence. The built-in default is `little`. |
| `global SYMBOL` | Adds big-endian evidence for storage associated with this global and permits initializer encoding for an eligible scalar, including an explicitly selected read-only scalar. The legacy `__vbe_` global prefix also supplies explicit big-endian evidence. |
| `little SYMBOL` | Assigns host order to the global. It takes precedence over `global` and the legacy prefix for that symbol. |
| `func SYMBOL` | Adds big-endian evidence when local address tracing reaches a pointer argument. Other accesses in the function follow the usual rules. |
| `func-little SYMBOL` | Skips conversions and mixed-pointer diagnostics for accesses in the named function. It takes precedence over `func` for the same name. Module-level global initializer encoding is separate. |
| `little-type SUBSTRING` | Adds host-order evidence when the traced `getelementptr` traverses a named LLVM structure and the name contains the substring. |
| `little-type-exact TYPE_NAME` | Adds host-order evidence for a named structure on this path only when the complete IR name matches exactly. |

The complete rule file in the [telemetry example](../examples/telemetry/telemetry.regions) selects two wire objects and the function whose pointer parameters carry encoded wire buffers:

```text
default little
global wire_command
global wire_reply
func telemetry_process
```

The following entries illustrate host-order exceptions. Replace the names with names verified in the IR of the application being ported:

```text
little host_increment
func-little host_adapter
little-type-exact struct.HostConfig
```

`little-type struct.HostConfig` can also match `struct.HostConfigShadow`. Use `little-type-exact struct.HostConfig` when only that named type should stay in host order. Legacy substring rules use literal, case-sensitive matching. Check named structure suffixes in the emitted IR after changing headers or compilers. The matcher examines encountered `getelementptr` instructions and constant expressions and checks both the source structure and structures indexed within an aggregate. Byte-address expressions and alias paths outside the local trace may provide no named structure.

## Precedence and traces

Access classification first exempts functions named by `func-little`. The pass then walks the address within the current LLVM function, including supported casts, `getelementptr`, selected loads and pointer spills, and alternatives joined by `select` or `phi`. For a pointer loaded from a local slot or a constant-offset aggregate field, the pass uses the stores that can reach that load. A write to a different field does not define the loaded pointer. At an encountered `getelementptr`, a packed source or indexed structure supplies big-endian evidence and a matching type name supplies host-order evidence. Packedness is a heuristic about representation. Check any host-order packed records explicitly.

For reliable tracing of a loaded pointer, VBE needs a single local allocation and a provable set of reaching stores. A mutable global pointer or a selection between addresses of different local slots does not provide that proof. The plugin diagnoses the dependent access even if the actual target happens to be in host order. Warning mode retains the earlier heuristic of tracing the container address in place of the pointee. It can therefore insert an unwanted swap or miss a required one. Strict mode rejects the dependent operation. Direct references to the objects, or separate reads before a branch merges the resulting numbers, avoid this ambiguity.

For a recognized local slot whose reaching stores cannot be established, VBE warns and leaves the dependent access unchanged. Strict mode rejects it. This includes a join with such a path. For resolved alternatives at a pointer join, VBE applies the usual classification and fallback to each traced alternative, then diagnoses disagreement. The classification priority is:

1. Host-order evidence from `little`, `little-type` or `little-type-exact`.
2. A constant global without an explicit `global` directive. Its stored value is treated as a host-order constant.
3. Explicit big-endian evidence from `global`, the legacy `__vbe_` prefix or a pointer argument selected by `func`.
4. A traced packed structure source type.
5. The configured default.

For example, a marked packed global stays host order if `little` also names it. Global initialization handles eligible writable scalars and homogeneous scalar arrays, and explicitly selected read-only scalars. Under `default little`, automatic packed-field selection can still diagnose an unsupported nonzero initializer on a writable global. A matching `little` or structure rule exempts the corresponding storage from this packed-field check. A `little` rule takes precedence over explicit big-endian markers and the default. A local scalar's storage order follows the destination's address evidence and the configured fallback. Reserve function exemptions for code whose affected accesses should all use host order.

The trace is local. VBE starts at the address operand (depth zero) and follows at most 12 edges per path, including GEPs, casts and alternatives at a join. A path that needs a thirteenth edge triggers a diagnostic even if a sibling path is known. Warning mode leaves the dependent access unchanged. Strict mode rejects the build. For example, an encoded global initializer may still be in big-endian storage when a warning leaves a deep load in host order. Resolve the diagnostic and check both the stored bytes and the decoded value. The edge limit does not give VBE visibility into aliases across calls or pointer transformations it cannot follow.

Exact global and function selectors use names within each compiler invocation. In a shared rule file, same-named internal definitions can match in different translation units. Use the build-wide rule check to detect duplicates, then rename the internal symbols or supply translation-unit-specific rule files and check each group separately. See [diagnosing mixed pointer origins](usage.md#diagnosing-mixed-pointer-origins) for ways to preserve the correct representation on both branches.
