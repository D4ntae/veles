import type { Condition, Configuration, FieldDescriptor, SchemaDocument } from './types';

const payloadFormatsByExtension: Record<string, string> = {
  '.exe': 'exe',
  '.dll': 'dll',
  '.bin': 'shellcode',
  '.raw': 'shellcode',
};

export function detectPayloadFormat(filename?: string): string | undefined {
  if (!filename) return undefined;
  const basename = filename.split(/[\\/]/).pop() ?? filename;
  const dot = basename.lastIndexOf('.');
  if (dot < 0) return undefined;
  return payloadFormatsByExtension[basename.slice(dot).toLowerCase()];
}

export function getPath(source: Configuration, path: string): unknown {
  return path.split('.').reduce<unknown>((value, key) => {
    if (!value || typeof value !== 'object' || Array.isArray(value)) return undefined;
    return (value as Record<string, unknown>)[key];
  }, source);
}

export function setPath(source: Configuration, path: string, value: unknown): Configuration {
  const result = structuredClone(source);
  const parts = path.split('.');
  let current: Record<string, unknown> = result;
  parts.forEach((part, index) => {
    if (index === parts.length - 1) {
      current[part] = value;
      return;
    }
    const child = current[part];
    if (!child || typeof child !== 'object' || Array.isArray(child)) current[part] = {};
    current = current[part] as Record<string, unknown>;
  });
  return result;
}

export function conditionMatches(config: Configuration, condition?: Condition, schema?: SchemaDocument): boolean {
  if (!condition) return true;
  const configured = getPath(config, condition.path);
  const descriptor = schema?.fields.find((field) => field.tomlPath === condition.path);
  const current = configured === undefined ? descriptor?.default : configured;
  return condition.operator === 'equals' ? current === condition.value : current !== condition.value;
}

export function selectedPluginIds(config: Configuration): Set<string> {
  const plugins = (config.plugins ?? {}) as Record<string, unknown>;
  const selected = new Set<string>();
  for (const name of (plugins.arsenal as string[] | undefined) ?? []) selected.add(`arsenal.${name}`);
  for (const category of ['delivery', 'processor', 'injection', 'output']) {
    const name = plugins[category];
    if (typeof name === 'string' && name) selected.add(`${category}.${name}`);
  }
  for (const name of (plugins.pipeline as string[] | undefined) ?? []) selected.add(`pipeline.${name}`);
  return selected;
}

export function fieldIsActive(field: FieldDescriptor, config: Configuration, schema?: SchemaDocument): boolean {
  return (field.owner === 'core' || selectedPluginIds(config).has(field.owner)) && conditionMatches(config, field.visibleWhen, schema);
}

function isPresent(value: unknown): boolean {
  return value !== undefined && value !== null && value !== '';
}

export function fieldValue(field: FieldDescriptor, config: Configuration): unknown {
  if (!field.tomlPath) return undefined;
  const value = getPath(config, field.tomlPath);
  return value === undefined ? field.default : value;
}

export function materializeConfiguration(
  schema: SchemaDocument,
  config: Configuration,
  files: Record<string, File | undefined>,
): Configuration {
  const plugins = (config.plugins ?? {}) as Record<string, unknown>;
  let result: Configuration = {
    plugins: {
      arsenal: [...((plugins.arsenal as string[] | undefined) ?? [])],
      pipeline: [...((plugins.pipeline as string[] | undefined) ?? [])],
      delivery: plugins.delivery,
      processor: plugins.processor,
      injection: plugins.injection,
      output: plugins.output,
    },
  };

  for (const field of schema.fields) {
    if (!field.tomlPath || field.format === 'payload-upload' || !fieldIsActive(field, config, schema)) continue;
    if (field.format === 'file-upload' && files[field.tomlPath]) continue;
    const value = fieldValue(field, config);
    if (!isPresent(value) && !field.required) continue;
    result = setPath(result, field.tomlPath, value);
  }
  return result;
}

export function validateConfiguration(
  schema: SchemaDocument,
  config: Configuration,
  payload?: File,
  files: Record<string, File | undefined> = {},
  payloadReference?: string,
): Record<string, string> {
  const errors: Record<string, string> = {};
  for (const field of schema.fields) {
    if (!field.tomlPath || !fieldIsActive(field, config, schema) || field.format === 'payload-upload') continue;
    const value = fieldValue(field, config);
    const required = field.required || conditionMatches(config, field.requiredWhen, schema) && Boolean(field.requiredWhen);
    const hasUpload = field.format === 'file-upload' && Boolean(files[field.tomlPath]);
    if (required && !isPresent(value) && !hasUpload) errors[field.tomlPath] = `${field.label} is required.`;
    if (field.pattern && isPresent(value) && !new RegExp(field.pattern).test(String(value))) {
      errors[field.tomlPath] = `${field.label} has an invalid format.`;
    }
  }
  const inputName = payload?.name
    ?? payloadReference
    ?? (typeof getPath(config, 'payload.path') === 'string' ? String(getPath(config, 'payload.path')) : undefined);
  const detectedFormat = detectPayloadFormat(inputName);
  const configuredFormat = getPath(config, 'payload.format');
  if (detectedFormat && configuredFormat !== detectedFormat) {
    errors['payload.format'] = `Input format is detected as ${detectedFormat} from the file extension.`;
  } else if (!detectedFormat && !isPresent(configuredFormat)) {
    errors['payload.format'] = 'Choose an input format for files other than .exe, .dll, .bin, or .raw.';
  }

  const payloadType = getPath(config, 'build.payload_type');
  const processorName = getPath(config, 'plugins.processor');
  if (typeof payloadType === 'string' && typeof processorName === 'string') {
    const processor = schema.plugins.find((plugin) => plugin.id === `processor.${processorName}`);
    if (processor?.supportedPayloadTypes && !processor.supportedPayloadTypes.includes(payloadType)) {
      errors['plugins.processor'] = `${processor.name} does not support ${payloadType} payloads.`;
    }
  }
  for (const constraint of schema.constraints) {
    if (!conditionMatches(config, constraint.when, schema)) continue;
    if (constraint.kind === 'any-of') {
      const satisfied = constraint.paths.some((path) => {
        if (path === 'payload.path') return Boolean(payload || payloadReference);
        return Boolean(files[path]) || isPresent(getPath(config, path));
      });
      if (!satisfied) errors[constraint.errorPath] = constraint.message;
    }
  }
  return errors;
}

export function initialConfiguration(schema: SchemaDocument): Configuration {
  return structuredClone(schema.initialConfiguration);
}
