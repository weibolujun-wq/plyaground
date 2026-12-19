"""Validate the actual case contract and bind file references to checked outputs."""
import json


def validate_schema(value, schema):
    # Only local JSON pointers. Never fetch resources named by a case.
    def local_only(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k in ('$ref', '$dynamicRef', '$recursiveRef') and not str(v).startswith('#'):
                    raise ValueError('external schema references are not supported')
                local_only(v)
        elif isinstance(x, list):
            for v in x:
                local_only(v)
    local_only(schema)
    try:
        from jsonschema import validators
    except ImportError as exc:
        raise ValueError('install jsonschema to verify this result schema') from exc
    cls = validators.validator_for(schema, default=None) if '$schema' in schema else validators.Draft202012Validator
    if cls is None:
        raise ValueError('unrecognized schema version')
    cls.check_schema(schema)
    error = next(cls(schema).iter_errors(value), None)
    if error:
        raise ValueError(f'result {error.json_path}: {error.message}')


def verify_result(spec, result, artwork):
    if not isinstance(result, dict) or 'case_id' not in spec or 'case_id' not in result:
        raise ValueError('case_id missing')
    def stable(x):
        return json.dumps(x, sort_keys=True, allow_nan=False)
    if stable(result['case_id']) != stable(spec['case_id']):
        raise ValueError('case_id changed')
    contract = spec.get('output_contract', {})
    if isinstance(contract, list):
        required = contract
    elif isinstance(contract, dict):
        required = contract.get('required', [])
        if 'required_fields' in contract:
            if not isinstance(required, list) or not isinstance(contract['required_fields'], list):
                raise ValueError('invalid required fields')
            required = required + contract['required_fields']
        if set(contract) - {'required','required_fields'}:
            schema = contract.get('result_schema', contract.get('schema', contract))
            if not isinstance(schema, dict) or not set(schema).intersection(
                    ('type','properties','required','allOf','anyOf','oneOf','$ref','const','enum','additionalProperties')):
                raise ValueError('unrecognized output_contract, adapt to case before delivery')
            validate_schema(result, schema)
    else:
        raise ValueError('unrecognized output_contract')
    if not isinstance(required, list):
        raise ValueError('expected array of required fields')
    for field in required:
        if not isinstance(field, str) or not field.strip():
            raise ValueError('invalid required field')
        if field not in result or result[field] is None:
            raise ValueError('missing result field: '+field)

    art = {'file_name','filename','artifact','artwork','artifact_path','artwork_path',
           'figure','figure_path','output_file','output_path','figure_file','image_path'}
    report = {'preflight_path','preflight_file','report_path','report_file'}
    allowed = {artwork, 'preflight.json'}

    def check_path(path, expected):
        if not isinstance(path, str) or path not in expected:
            raise ValueError('file reference does not match verified output: '+repr(path))

    def visit(obj, context=None):
        if isinstance(obj, list):
            for item in obj:
                visit(item, context)
        elif isinstance(obj, dict):
            for key, value in obj.items():
                role = None
                if key in ('path','file','filename','file_name') and context:
                    check_path(value, context)
                    continue
                if key in art or key in report or (key in ('report','preflight') and isinstance(value,str)):
                    expected = {artwork} if key in art else {'preflight.json'}
                    if isinstance(value, dict):
                        role = expected
                        paths = [value[k] for k in ('path','file_name','filename','file') if k in value]
                        if not paths:
                            raise ValueError('missing file path: '+key)
                        for path in paths:
                            check_path(path, expected)
                    else:
                        check_path(value, expected)
                elif key in ('path','file'):
                    check_path(value, allowed)
                elif key in ('files','artifacts','outputs') and isinstance(value,dict):
                    for item in value.values():
                        if isinstance(item,str):
                            check_path(item,allowed)
                elif key in ('files','artifacts','outputs') and isinstance(value, list):
                    for item in value:
                        if isinstance(item, str):
                            check_path(item, allowed)
                        elif not isinstance(item, dict) or not set(item).intersection(
                                {'path','file','file_name','filename','artifact','artwork'}):
                            raise ValueError('missing file reference')
                if isinstance(value, (dict,list)):
                    visit(value,role)
    visit(result)
