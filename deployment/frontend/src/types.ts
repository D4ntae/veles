export type Primitive = string | number | boolean | null;

export interface Condition {
  path: string;
  operator: 'equals' | 'not-equals';
  value: Primitive;
}

export interface Choice {
  value: string | number | boolean;
  label: string;
}

export interface FileOption {
  value: string;
  label: string;
  url: string;
  size?: number;
}

export interface FieldDescriptor {
  key: string;
  tomlPath: string | null;
  owner: string;
  label: string;
  type: 'string' | 'boolean' | 'integer' | 'path' | 'array';
  description: string;
  required: boolean;
  secret: boolean;
  default?: unknown;
  minimum: number | null;
  maximum: number | null;
  choices: Choice[] | null;
  widget?: string;
  format?: string;
  placeholder?: string;
  pattern?: string;
  accept?: string;
  fileOptionsEndpoint?: string;
  section?: string;
  visibleWhen?: Condition;
  requiredWhen?: Condition;
}

export interface PluginDescriptor {
  id: string;
  name: string;
  description: string;
  category: 'arsenal' | 'delivery' | 'injection' | 'output' | 'pipeline' | 'processor';
  fieldKeys: string[];
  supportedPayloadTypes?: string[];
}

export interface CategoryDescriptor {
  id: string;
  label: string;
  title: string;
  description: string;
  selection: 'none' | 'single' | 'multiple' | 'ordered';
  default: string | string[] | null;
  order: number;
  configPath: string | null;
}

export interface ConstraintDescriptor {
  kind: 'any-of';
  paths: string[];
  message: string;
  errorPath: string;
  when?: Condition;
}

export interface SchemaDocument {
  version: number;
  plugins: PluginDescriptor[];
  fields: FieldDescriptor[];
  categories: CategoryDescriptor[];
  constraints: ConstraintDescriptor[];
  initialConfiguration: Configuration;
  llvmPasses: string[];
}

export interface Artifact {
  id: string;
  status: 'queued' | 'building' | 'succeeded' | 'failed' | 'cancelled';
  message: string;
  profile_source?: string;
  preset_name?: string | null;
  output_plugin?: string | null;
  output_count?: number | null;
  exit_code?: number | null;
  created_at?: string;
  started_at?: string | null;
  finished_at?: string | null;
  status_url: string;
  log_url: string;
  download_url: string | null;
}

export type Configuration = Record<string, unknown>;
