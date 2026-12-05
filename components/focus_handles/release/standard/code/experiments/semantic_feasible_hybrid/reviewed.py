"""Verbatim reviewed normalization, independent validator and M/E control; no historical CLI."""
from copy import deepcopy
import json,hashlib,time
def raw(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False) + "\n").encode("utf-8")


def sha(value):
    return hashlib.sha256(value).hexdigest()


def identity(value):
    return sha(raw(value))


def require(condition, message):
    if not condition:
        raise ValueError(message)


def decode(body):
    """Reject duplicates at every depth, including the saved raw model reply."""
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, "DUPLICATE_JSON_KEY:" + key)
            result[key] = value
        return result
    def invalid(value):
        raise ValueError("NONFINITE_JSON:" + value)
    return json.loads(body, object_pairs_hook=pairs, parse_constant=invalid)


def normalize(plan, catalog, mapping, contract, count_bounds=(3, 9)):
    """Fail closed on unsupported schemas; recover the complete original atoms."""
    require(set(plan["occupancy"]) == {"min", "max"}, "UNSUPPORTED_OCCUPANCY_FIELDS")
    lo, hi = plan["occupancy"]["min"], plan["occupancy"]["max"]
    require(type(lo) is int and type(hi) is int and 1 <= lo <= hi, "INVALID_OCCUPANCY")
    config = contract.PilotConfig.from_dict(plan["configuration"])
    components = plan["components"]
    require(type(components) is dict and components, "COMPONENTS_REQUIRED")
    for key, component in components.items():
        require(type(key) is str and set(component) == {"component_id", "entity_ids"}, "UNSUPPORTED_COMPONENT")
    require([(c["component_id"], c["entity_ids"]) for c in components.values()] ==
            [(c.component_id, list(c.entity_ids)) for c in config.components], "ORIGINAL_ATOM_MISMATCH")
    entities = [e for c in components.values() for e in c["entity_ids"]]
    require(len(entities) == len(set(entities)) and set(entities) == set(config.entity_ids), "ENTITY_COVERAGE")
    require(catalog["status"] == "VALID_CATALOG" and identity(catalog["response"]) == catalog["catalog_identity"], "CATALOG_IDENTITY")
    services = catalog["response"]["services"]
    ids = [s["service_id"] for s in services]
    require(all(type(g) is str and g.strip() for g in ids) and len(ids) == len(set(ids)), "CATALOG_IDS")
    require(catalog["service_count"] == len(ids) and count_bounds[0] <= len(ids) <= count_bounds[1], "COUNT_BOUNDS")
    require(type(mapping) is dict and set(mapping) == set(components), "COMPONENT_COVERAGE")
    require(all(type(g) is str and g in ids for g in mapping.values()), "UNKNOWN_OWNER")
    for rule in plan["configuration"]["constraints"]:
        expected = {"type", "entity_a", "entity_b"} if rule["type"] == "must_separate" else {"type", "entity_ids"}
        require(rule["type"] in {"must_separate", "must_co_locate"} and set(rule) == expected, "UNSUPPORTED_CONSTRAINT")
    return dict(components=deepcopy(components), entity_ids=list(config.entity_ids),
                component_entity_masses={k: len(c["entity_ids"]) for k, c in components.items()},
                occupancy_by_service={g: dict(min=lo, max=hi) for g in ids},
                typed_constraints=deepcopy(plan["configuration"]["constraints"]),
                original_configuration=deepcopy(plan["configuration"]), service_count_bounds=list(count_bounds),
                fixed_service_count=len(ids), nonempty=True, exact_coverage=True, indivisible_atoms=True,
                domain={k: sorted(ids) for k in components}, domain_is_unranked=True,
                other_architectural_constraints=[], original_count_six_is_evaluation_reference_only=True)


def validation(contract, plan, catalog, mapping):
    """Independent call to the complete existing validator, with no solver code."""
    return contract.validate_assignment(raw(dict(assignment=mapping)).decode(), deepcopy(plan), deepcopy(catalog))


def loads(spec, mapping):
    return {g: sum(spec["component_entity_masses"][k] for k in mapping if mapping[k] == g)
            for g in spec["occupancy_by_service"]}


def solve(spec, incoming, before_valid, cp, timeout, seed):
    if before_valid:
        return deepcopy(incoming), dict(status="FIXED_POINT_PROVED", primary_status="NOT_RUN_FIXED_POINT",
            secondary_status="NOT_RUN_FIXED_POINT", M=0, E=0, M_lower_bound=0, E_lower_bound=0,
            primary_optimal=True, secondary_optimal=True, proof="Original full validator passed; both nonnegative objectives attain zero.",
            phases=[], solver_calls=0, solver_wall_seconds=0, solver_cpu_seconds=0)
    keys = sorted(spec["components"])
    groups = sorted(spec["occupancy_by_service"])
    masses = spec["component_entity_masses"]
    model = cp.CpModel()
    x = {(k, g): model.new_bool_var(f"x_{i}_{j}") for i, k in enumerate(keys) for j, g in enumerate(groups)}
    for k in keys:
        model.add(sum(x[k, g] for g in groups) == 1)
    for g in groups:
        mass = sum(masses[k] * x[k, g] for k in keys)
        bound = spec["occupancy_by_service"][g]
        model.add(mass >= bound["min"])
        model.add(mass <= bound["max"])
    entity_atom = {e: k for k, c in spec["components"].items() for e in c["entity_ids"]}
    for rule in sorted(spec["typed_constraints"], key=lambda v: raw(v)):
        if rule["type"] == "must_separate":
            a, b = entity_atom[rule["entity_a"]], entity_atom[rule["entity_b"]]
            for g in groups:
                model.add(x[a, g] + x[b, g] <= 1)
        else:
            atoms = sorted({entity_atom[e] for e in rule["entity_ids"]})
            for k in atoms[1:]:
                for g in groups:
                    model.add(x[atoms[0], g] == x[k, g])
    M = sum(1 - x[k, incoming[k]] for k in keys)
    E = sum(masses[k] * (1 - x[k, incoming[k]]) for k in keys)
    phases, best = [], None
    started = time.perf_counter()
    for name, objective in (("M", M), ("E", E)):
        remaining = timeout - (time.perf_counter() - started)
        if remaining <= 0:
            break
        model.minimize(objective)
        solver = cp.CpSolver()
        solver.parameters.max_time_in_seconds = remaining
        solver.parameters.num_search_workers = 1
        solver.parameters.random_seed = seed
        solver.parameters.log_search_progress = False
        solver.parameters.enumerate_all_solutions = False
        cpu_start = time.process_time()
        status = solver.solve(model)
        cpu = time.process_time() - cpu_start
        feasible = status in (cp.OPTIMAL, cp.FEASIBLE)
        phase = dict(objective=name, status=solver.status_name(status),
            objective_value=int(round(solver.objective_value)) if feasible else None,
            best_bound=solver.best_objective_bound, wall_seconds=solver.wall_time,
            process_cpu_seconds=cpu, deterministic_time=solver.response_proto.deterministic_time,
            branches=solver.num_branches, conflicts=solver.num_conflicts,
            settings=str(solver.parameters), model_sha256=sha(model.proto.SerializeToString(deterministic=True)))
        phases.append(phase)
        if feasible:
            best = {k: next(g for g in groups if solver.value(x[k, g])) for k in keys}
        if name == "M":
            if status != cp.OPTIMAL:
                break  # Never optimize E on an unproved primary incumbent.
            model.add(M == phase["objective_value"])
    primary = phases[0]
    secondary = phases[1] if len(phases) == 2 else None
    report = dict(status="OPTIMAL" if secondary and secondary["status"] == "OPTIMAL" else
                  ("FEASIBLE" if best is not None else primary["status"]),
        primary_status=primary["status"], secondary_status=secondary["status"] if secondary else "NOT_RUN",
        M=None if best is None else sum(best[k] != incoming[k] for k in keys),
        E=None if best is None else sum(masses[k] for k in keys if best[k] != incoming[k]),
        M_lower_bound=primary["best_bound"], E_lower_bound=secondary["best_bound"] if secondary else None,
        primary_optimal=primary["status"] == "OPTIMAL", secondary_optimal=bool(secondary and secondary["status"] == "OPTIMAL"),
        proof="CP-SAT statuses and bounds; no arithmetic lower bound was inserted into the model.",
        phases=phases, solver_calls=len(phases), solver_wall_seconds=sum(p["wall_seconds"] for p in phases),
        solver_cpu_seconds=sum(p["process_cpu_seconds"] for p in phases))
    return best, report

