"""Verify offline contract sources and generate their reproducible handoff views."""

import argparse
import base64
import hashlib
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent.parent
MODULES = ('shared.json', 'core.json', 'preparation.json', 'delivery.json', 'native.json')
DIALECT = 'https://json-schema.org/draft/2020-12/schema'
STATUSES = {
    '400': 'Invalid schema, version or hash',
    '401': 'Missing or invalid service credential',
    '403': 'Role or resource scope forbidden',
    '404': 'Resource absent in authorized scope',
    '409': 'State, revision, claim, idempotency or effect conflict',
    '413': 'Request exceeds the configured limit',
    '429': 'Rate limit or a known policy gate rejection before effect consumption',
    '503': 'Dependency unavailable before a proven effect',
    '500': 'Unexpected server failure, inspect durable outcome',
}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f'Duplicate JSON member {key}')
        result[key] = value
    return result


def load(path):
    return json.loads(path.read_text(encoding='utf-8'), object_pairs_hook=unique_object)


def dump(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode('utf-8')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def schema_nodes(node):
    if isinstance(node, dict):
        yield node
        for key, child in node.items():
            if key not in {'examples', 'default', 'const', 'enum'}:
                yield from schema_nodes(child)
    elif isinstance(node, list):
        for child in node:
            yield from schema_nodes(child)


def source_digest():
    lines = ''.join(f'{name}:{sha((HERE / name).read_bytes())}\n' for name in sorted(MODULES))
    return sha(lines.encode('ascii'))


def verify_and_derive():
    registry = load(HERE.parent / 'CONTAINER_REGISTRY.json')
    roles = {item['id']: item for item in registry['services']}
    require(list(roles) == [f'S{i:02}' for i in range(1, 43)], 'Invalid role coverage')
    require(len({item['service'] for item in roles.values()}) == 42, 'Duplicate role name')
    defs, operations, tasks, bindings = {}, {}, {}, []
    routes = set()
    for file in MODULES:
        module = load(HERE / file)
        for name, schema in module['schemas'].items():
            require(name not in defs, f'Duplicate schema {name}')
            defs[name] = schema
        for op in module['operations']:
            name, provider = op['id'], op['provider']
            require(name not in operations and provider in roles, f'Invalid operation {name}')
            slug = roles[provider]['service']
            route = op['method'], op['path']
            require(route[0] == 'POST' and route[1].startswith(f'/v1/{slug}/'), f'Invalid route {name}')
            require(route not in routes and bool(op['callers']), f'Duplicate or uncallable route {name}')
            require(set(op['callers']) <= roles.keys(), f'Unknown caller in {name}')
            require(op['effect'] in {'read', 'write', 'external'}, f'Unknown effect in {name}')
            routes.add(route)
            operations[name] = op
        for task in module['tasks']:
            name = task['type']
            require(name not in tasks and task['worker'] in roles, f'Invalid task {name}')
            require(task['producers'] and set(task['producers']) <= roles.keys(), f'Invalid producers {name}')
            tasks[name] = task
        bindings.extend(module.get('bindings', []))
    for b in bindings:
        require(b['provider'] in roles and set(b['callers']) <= roles.keys(), 'Unknown native role')
        require(b['operations'], 'Empty native operation subset')
    names = defs.keys()
    for op in operations.values():
        require({op['request'], op['response']} <= names, f'Unknown schema in {op["id"]}')
    for task in tasks.values():
        require({task['input'], task['output']} <= names, f'Unknown schema in {task["type"]}')
        require(all(task['worker'] in operations[op]['callers'] for op in ('jobs.claim', 'jobs.complete')),
                f'Worker cannot claim or complete {task["type"]}')
        require(set(task['producers']) <= set(operations['state.write']['callers']),
                f'Producer cannot write outbox for {task["type"]}')
    selector = defs['TaskEnvelope']
    require(set(selector['properties']['task_type']['enum']) == tasks.keys(), 'Task selector drift')
    selected = {
        rule['if']['properties']['task_type']['const']: rule['then']['properties']['payload']['$ref']
        for rule in selector['allOf']
    }
    require(selected == {key: '#/$defs/' + task['input'] for key, task in tasks.items()}, 'Task payload selector drift')
    require(operations['jobs.submit']['callers'] == ['S02'], 'Unexpected outbox relay')
    bundled = {'$schema': DIALECT, '$defs': defs}
    checker = FormatChecker()

    def validate(schema, value):
        Draft202012Validator({'$schema': DIALECT, '$defs': defs, **schema}, format_checker=checker).validate(value)

    examples = 0
    for name, schema in defs.items():
        Draft202012Validator.check_schema(schema)
        for node in schema_nodes(schema):
            if '$ref' in node:
                ref = node['$ref']
                require(ref.startswith('#/$defs/') and ref[8:] in names, f'Unresolved ref {name}: {ref}')
            for value in node.get('examples', []):
                validate(node, value)
                examples += 1

    vectors = load(HERE / 'vectors.json')
    for case in vectors['schema_cases']:
        schema = {'$ref': '#/$defs/' + case['schema']}
        validator = Draft202012Validator({'$defs': defs, **schema}, format_checker=checker)
        require(validator.is_valid(case['value']) == case['valid'], f'Vector mismatch {case["id"]}')
    for case in vectors['hash_cases']:
        content = base64.b64decode(case['utf8_base64'], validate=True)
        require(sha(content) == case['sha256'], f'Hash vector mismatch {case["id"]}')
    for route in vectors['routes']:
        for edge in route['edges']:
            op = operations[edge['operation']]
            require(edge['caller'] in op['callers'] and edge['provider'] == op['provider'], f'Route ACL mismatch {edge}')
    for edge in vectors['task_chain']:
        task = tasks[edge['task_type']]
        require(task['worker'] == edge['worker'] and edge['producer'] in task['producers'], f'Task mismatch {edge}')
    require('S27' not in operations['state.use_effect']['callers'], 'Feedback direct Send capability')
    require('feedback_reply' not in defs['CoreEffectStep']['enum'], 'Feedback direct Send permit')

    digest = source_digest()
    handoffs = {}
    api_paths = {}
    for role_id, role in roles.items():
        spec = HERE.parent / role['spec']
        require(spec.is_file(), f'Missing individual spec {role_id}')
        provides = [op for op in operations.values() if op['provider'] == role_id]
        calls = [op for op in operations.values() if role_id in op['callers']]
        worker = [task for task in tasks.values() if task['worker'] == role_id]
        produces = [task for task in tasks.values() if role_id in task['producers']]
        native = [b for b in bindings if b['provider'] == role_id or role_id in b['callers']]
        require(any((provides, calls, worker, native)), f'Role lacks integration boundary {role_id}')
        peers = {op['provider'] for op in calls} | {
            b['provider'] for b in native if role_id in b['callers'] and b['port'] is not None
        }
        handoffs[role_id] = {
            'service': role['service'], 'spec': '../' + role['spec'], 'first_stage': role['first_stage'],
            'profile': role['profile'], 'provides': [op['id'] for op in provides],
            'calls': [op['id'] for op in calls], 'handles_tasks': [t['type'] for t in worker],
            'may_write_outbox_for': [t['type'] for t in produces], 'native_bindings': native,
            'peer_config': {f'RECEPT_URL_{roles[p]["service"].upper().replace("-", "_")}': p for p in sorted(peers)},
        }
    for op in operations.values():
        def content(name):
            return {'application/json': {'schema': {'$ref': './schemas.json#/$defs/' + name}}}

        responses = {'200': {'description': 'Typed operation result', 'content': content(op['response'])}}
        for code, label in STATUSES.items():
            responses[code] = {'description': label, 'content': content('ErrorBody')}
        api_paths[op['path']] = {'post': {
            'operationId': op['id'], 'description': op['semantics'], 'x-provider': op['provider'],
            'x-callers': op['callers'], 'x-effect': op['effect'], 'x-contract': op['contract'],
            'servers': [{'url': f'http://{roles[op["provider"]]["service"]}:8000'}],
            'parameters': [
                {'in': 'header', 'name': 'X-Recept-Contract', 'required': True, 'schema': {'const': '1'}},
                {'in': 'header', 'name': 'X-Recept-Contract-SHA256', 'required': True, 'schema': {'const': digest}},
            ],
            'requestBody': {'required': True, 'content': content(op['request'])}, 'responses': responses,
        }}
    app_roles = {op['provider'] for op in operations.values()} | {task['worker'] for task in tasks.values()}
    for kind in ('live', 'ready'):
        body = {'application/json': {'schema': {'$ref': './schemas.json#/$defs/ServiceHealth'}}}
        responses = {'200': {'description': kind, 'content': body}}
        if kind == 'ready':
            responses['503'] = {'description': 'not_ready', 'content': body}
        api_paths[f'/health/{kind}'] = {'get': {
            'operationId': f'health.{kind}', 'x-provider-roles': sorted(app_roles),
            'servers': [{'url': f'http://{roles[role_id]["service"]}:8000'} for role_id in sorted(app_roles)],
            'responses': responses,
        }}
    api = {
        'openapi': '3.1.0', 'info': {'title': 'MAX postiz recept internal APIs', 'version': '1.3.2'},
        'jsonSchemaDialect': DIALECT, 'x-contract-sha256': digest,
        'security': [{'serviceToken': []}],
        'components': {'securitySchemes': {'serviceToken': {'type': 'http', 'scheme': 'bearer'}}},
        'paths': api_paths,
    }
    manifest = {'version': '1', 'contract_sha256': digest, 'roles': handoffs, 'operations': operations, 'tasks': tasks}
    outputs = {'schemas.json': bundled, 'openapi.json': api, 'ROLE_HANDOFFS.json': manifest}
    counts = {'roles': len(roles), 'schemas': len(defs), 'http_operations': len(operations),
              'task_types': len(tasks), 'native_bindings': len(bindings), 'embedded_examples': examples,
              'schema_vectors': len(vectors['schema_cases']), 'hash_vectors': len(vectors['hash_cases']),
              'verified_route_edges': sum(len(r['edges']) for r in vectors['routes'])}
    return outputs, counts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--write', action='store_true', help='Regenerate the three derived JSON views')
    mode.add_argument('--role', choices=[f'S{i:02}' for i in range(1, 43)], help='Print one role handoff')
    args = parser.parse_args()
    outputs, counts = verify_and_derive()
    for name, value in outputs.items():
        path = HERE / name
        if args.write:
            path.write_bytes(dump(value))
        else:
            require(path.is_file() and path.read_bytes() == dump(value), f'Stale derived view {name}')
    if args.role:
        manifest = outputs['ROLE_HANDOFFS.json']
        role = manifest['roles'][args.role]
        operation_ids = dict.fromkeys(role['provides'] + role['calls'])
        task_ids = dict.fromkeys(role['handles_tasks'] + role['may_write_outbox_for'])
        print(json.dumps({
            'role_id': args.role, 'contract_sha256': manifest['contract_sha256'],
            'schema_file': 'schemas.json', 'role': role,
            'operations': [manifest['operations'][name] for name in operation_ids],
            'tasks': [manifest['tasks'][name] for name in task_ids],
        }, ensure_ascii=True, indent=2))
    else:
        print(json.dumps(counts, sort_keys=True))


if __name__ == '__main__':
    main()

