package atlas.mission

import rego.v1

default allow := false

# External policy is an additional deny gate, never a grant of authority.
allow if {
    input.operation == "claim"
    input.effect == "read"
    input.backend in {"rakazo", "infinitary"}
    input.attempt >= 1
    input.attempt <= 3
    input.verified_required == true
}
