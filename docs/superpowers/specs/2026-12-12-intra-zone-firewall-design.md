# Same-Zone Guest Traffic Firewall Design

## Intent

Allow guests in the same workload zone to communicate through the host's
bridge-netfilter path. This is needed for `pg1` to reach `etcd1` on TCP 2379;
the active firewall currently accepts inter-zone traffic but drops this
same-zone traffic.

## Scope and constraints

- Update the generated `inet pg_ha_lab` forwarding policy and its renderer tests.
- Allow traffic only when it enters and leaves the same configured zone bridge,
  and both source and destination addresses belong to that zone's CIDR.
- Put the accept rules before the existing lab-bridge drop rules.
- Preserve inter-zone, client, egress, NAT, and unrelated host firewall policy.
- Do not apply firewall changes to the live host as part of this code change.

## Approaches

- **Allow same-zone traffic (selected):** add a scoped same-bridge, same-CIDR
  accept for each zone. This matches the requested behavior and the existing
  inter-zone policy.
- Allow only TCP 2379: smaller port exposure, but does not satisfy the request
  to allow same-zone traffic generally.
- Remove the bridge drop: broader and less safe because it could permit other
  forwarding involving lab bridges.

## Verification

Add regression coverage asserting a same-zone accept for each zone and that
these rules precede the final drops. Run the firewall renderer unit tests and
the full test suite. Applying the generated firewall to the host remains a
separate operational step.
