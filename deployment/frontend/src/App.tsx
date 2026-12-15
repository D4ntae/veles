/*
THESIS: A dense operator workbench keeps every build decision visible and rejects the empty, card-heavy dashboard pattern.
OWN-WORLD: Layered graphite planes, fine-grain texture, Barlow hierarchy, compact controls, and Veles red reserved for selection and action.
STORY: Choose the implementation, configure its inputs, verify the resolved profile, then queue and observe the build.
FIRST VIEWPORT: A compact category rail, information-rich configuration canvas, and persistent resolved profile fill the working frame.
FORM: Refined incumbent build rack; surface seed bcf8f799.
*/
import { useEffect, useMemo, useRef, useState } from 'react';
import type { FormEvent } from 'react';
import { accessToken, apiFetch, setAccessToken } from './api';
import {
  detectPayloadFormat,
  fieldIsActive,
  fieldValue,
  getPath,
  initialConfiguration,
  materializeConfiguration,
  setPath,
  validateConfiguration,
} from './config';
import type {
  Artifact,
  CategoryDescriptor,
  Choice,
  Configuration,
  FieldDescriptor,
  FileOption,
  PluginDescriptor,
  SchemaDocument,
} from './types';

type SectionId = string;

function SectionHeader({ category }: { category: CategoryDescriptor }) {
  return <header className="section-header"><h1 id="section-title">{category.title}</h1><p>{category.description}</p></header>;
}
type Files = Record<string, File | undefined>;
type RequestError = { title: string; message: string };

function ActionIcon({ name }: { name: 'up' | 'down' | 'close' | 'right' }) {
  const path = name === 'up'
    ? <path d="m6 10 6-6 6 6M12 4v16" />
    : name === 'down'
      ? <path d="m6 14 6 6 6-6M12 20V4" />
      : name === 'close'
        ? <path d="m6 6 12 12M18 6 6 18" />
        : <path d="M5 12h14m-5-5 5 5-5 5" />;
  return <svg className="action-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{path}</svg>;
}

function SectionIcon({ section }: { section: SectionId }) {
  let paths = <></>;
  switch (section) {
    case 'build':
      paths = <path d="M14.7 6.3a4 4 0 0 1-5 5l-5.3 5.3a2 2 0 0 1-2.8-2.8l5.3-5.3a4 4 0 0 1 5-5L9.5 5.9l2.6 2.6 2.6-2.2Z" />;
      break;
    case 'delivery':
      paths = <><path d="M12 3v10" /><path d="m8 9 4 4 4-4" /><path d="M4 18h16" /></>;
      break;
    case 'pipeline':
      paths = <><circle cx="5" cy="5" r="2" /><circle cx="19" cy="12" r="2" /><circle cx="5" cy="19" r="2" /><path d="M7 5h2a3 3 0 0 1 3 3v1a3 3 0 0 0 3 3h2" /><path d="M7 19h2a3 3 0 0 0 3-3v-1a3 3 0 0 1 3-3" /></>;
      break;
    case 'injection':
      paths = <><path d="M3 12h14" /><path d="m13 8 4 4-4 4" /><path d="M21 5v14" /></>;
      break;
    case 'arsenal':
      paths = <><path d="M12 3 19 6v5c0 4.5-3 7-7 9-4-2-7-4.5-7-9V6l7-3Z" /><path d="M9 12h6" /><path d="M12 9v6" /></>;
      break;
    case 'output':
      paths = <><path d="m4 7 8-4 8 4-8 4-8-4Z" /><path d="M4 7v10l8 4 8-4V7" /><path d="M12 11v10" /></>;
      break;
    default:
      paths = <><rect x="4" y="4" width="16" height="16" rx="2" /><path d="M8 9h8M8 13h8M8 17h5" /></>;
  }
  return <svg className="section-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{paths}</svg>;
}

const MAX_LOG_LENGTH = 1_000_000;

function fieldInputId(field: FieldDescriptor): string {
  return `field-${field.key.replaceAll('.', '-')}`;
}

function sectionForError(schema: SchemaDocument, path: string): SectionId {
  const constraint = schema.constraints.find((candidate) => candidate.errorPath === path);
  const field = schema.fields.find((candidate) => candidate.tomlPath === path)
    ?? schema.fields.find((candidate) => candidate.tomlPath !== null && constraint?.paths.includes(candidate.tomlPath));
  if (field?.section) return field.section;
  return field?.owner.split('.', 1)[0] ?? path.split('.', 1)[0] ?? 'build';
}

function pluginName(plugin: PluginDescriptor): string {
  return plugin.id.split('.', 2)[1];
}

function artifactTime(artifact: Artifact): string {
  const value = artifact.finished_at ?? artifact.started_at ?? artifact.created_at;
  if (!value) return 'time unavailable';
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return 'time unavailable';
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: 'short',
    timeStyle: 'short',
  }).format(date);
}

function validationLabel(schema: SchemaDocument, path: string): string {
  const direct = schema.fields.find((field) => field.tomlPath === path);
  if (direct) return direct.label;
  const constraint = schema.constraints.find((candidate) => candidate.errorPath === path);
  const field = schema.fields.find((candidate) => candidate.tomlPath !== null && constraint?.paths.includes(candidate.tomlPath));
  return field?.label ?? path;
}

function apiError(payload: unknown): string {
  if (!payload || typeof payload !== 'object') return 'The request failed.';
  const detail = (payload as { detail?: unknown }).detail;
  if (typeof detail === 'string') return detail;
  if (detail && typeof detail === 'object') {
    const message = (detail as { message?: unknown }).message;
    const output = (detail as { output?: unknown }).output;
    return [message, output].filter((item) => typeof item === 'string').join('\n\n') || 'The request failed.';
  }
  return 'The request failed.';
}

function formatFileSize(size?: number): string {
  if (size == null || !Number.isFinite(size)) return '';
  if (size < 1024) return `${size} B`;
  const units = ['KB', 'MB', 'GB'];
  let value = size / 1024;
  let unit = units[0];
  for (let index = 1; index < units.length && value >= 1024; index += 1) {
    value /= 1024;
    unit = units[index];
  }
  return `${value >= 10 ? value.toFixed(0) : value.toFixed(1)} ${unit}`;
}

function responseFilename(response: Response, fallback: string): string {
  const disposition = response.headers.get('Content-Disposition') ?? '';
  const encoded = /filename\*=UTF-8''([^;]+)/i.exec(disposition)?.[1];
  const quoted = /filename="([^"]+)"/i.exec(disposition)?.[1];
  const plain = /filename=([^;]+)/i.exec(disposition)?.[1]?.trim();
  let candidate = quoted ?? plain;
  if (encoded) {
    try {
      candidate = decodeURIComponent(encoded);
    } catch {
      // Fall back to the plain filename when the encoded value is malformed.
    }
  }
  return candidate?.split(/[\\/]/).pop() || fallback;
}

function FieldControl({
  field,
  value,
  error,
  file,
  choices,
  fileOptions,
  selectedFileOption,
  fileOptionsLoading = false,
  onChange,
  onFile,
  onFileOption,
}: {
  field: FieldDescriptor;
  value: unknown;
  error?: string;
  file?: File;
  choices?: Choice[];
  fileOptions?: FileOption[];
  selectedFileOption?: string;
  fileOptionsLoading?: boolean;
  onChange: (value: unknown) => void;
  onFile: (file?: File) => void;
  onFileOption?: (value?: string) => void;
}) {
  const inputId = fieldInputId(field);
  const help = field.description;
  const describedBy = [help ? `${inputId}-help` : '', error ? `${inputId}-error` : ''].filter(Boolean).join(' ') || undefined;

  if (field.type === 'boolean') {
    return (
      <div className={`field-row field-toggle ${error ? 'has-error' : ''}`}>
        <div>
          <label htmlFor={inputId}>{field.label}</label>
          {help && <p id={`${inputId}-help`}>{help}</p>}
        </div>
        <input
          id={inputId}
          type="checkbox"
          checked={Boolean(value)}
          onChange={(event) => onChange(event.target.checked)}
          aria-describedby={describedBy}
        />
        {error && <p className="field-error" id={`${inputId}-error`}>{error}</p>}
      </div>
    );
  }

  if (field.format === 'file-upload' || field.format === 'payload-upload') {
    return (
      <div className={`field-row ${error ? 'has-error' : ''}`}>
        <label htmlFor={inputId}>{field.label}</label>
        {help && <p id={`${inputId}-help`}>{help}</p>}
        <div className="file-picker">
          {field.fileOptionsEndpoint && (
            <select
              aria-label={`Standard ${field.label}`}
              value={selectedFileOption ?? ''}
              disabled={fileOptionsLoading}
              onChange={(event) => onFileOption?.(event.target.value || undefined)}
            >
              <option value="">{fileOptionsLoading ? 'Loading standard files…' : 'Choose a standard file…'}</option>
              {(fileOptions ?? []).map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}{option.size == null ? '' : ` · ${formatFileSize(option.size)}`}
                </option>
              ))}
            </select>
          )}
          {field.fileOptionsEndpoint && <span className="file-picker-or">or upload from this device</span>}
          <label className="file-control" htmlFor={inputId}>
            <span>{file?.name ?? 'Choose local file'}</span>
            <strong>{file ? 'Replace' : 'Browse'}</strong>
          </label>
          <input
            className="visually-hidden"
            id={inputId}
            type="file"
            accept={field.accept}
            onChange={(event) => onFile(event.target.files?.[0])}
            aria-describedby={describedBy}
          />
          {(file || selectedFileOption) && <button className="text-button" type="button" onClick={() => file ? onFile(undefined) : onFileOption?.(undefined)}>Clear selection</button>}
        </div>
        {error && <p className="field-error" id={`${inputId}-error`}>{error}</p>}
      </div>
    );
  }

  if (field.widget === 'ordered-multi-select') {
    const selected = Array.isArray(value) ? value.map(String) : [];
    const available = (choices ?? field.choices ?? []).filter((choice) => !selected.includes(String(choice.value)));
    return (
      <div className={`field-row ${error ? 'has-error' : ''}`}>
        <div className="field-heading">
          <label htmlFor={inputId}>{field.label}</label>
          {help && <p id={`${inputId}-help`}>{help}</p>}
        </div>
        <div className="ordered-list">
          {selected.map((item, index) => (
            <div className="ordered-item" key={item}>
              <span><b>{index + 1}</b>{item}</span>
              <span className="ordered-actions">
                <button type="button" disabled={index === 0} aria-label={`Move ${item} up`} onClick={() => {
                  const next = [...selected];
                  [next[index - 1], next[index]] = [next[index], next[index - 1]];
                  onChange(next);
                }}><ActionIcon name="up" /></button>
                <button type="button" disabled={index === selected.length - 1} aria-label={`Move ${item} down`} onClick={() => {
                  const next = [...selected];
                  [next[index], next[index + 1]] = [next[index + 1], next[index]];
                  onChange(next);
                }}><ActionIcon name="down" /></button>
                <button type="button" aria-label={`Remove ${item}`} onClick={() => onChange(selected.filter((entry) => entry !== item))}><ActionIcon name="close" /></button>
              </span>
            </div>
          ))}
          {selected.length === 0 && <p className="empty-inline">No stages selected.</p>}
        </div>
        <select id={inputId} value="" onChange={(event) => event.target.value && onChange([...selected, event.target.value])}>
          <option value="">Add an option…</option>
          {available.map((choice) => <option key={String(choice.value)} value={String(choice.value)}>{choice.label}</option>)}
        </select>
        {error && <p className="field-error" id={`${inputId}-error`}>{error}</p>}
      </div>
    );
  }

  if (field.choices) {
    const selectedValue = value == null && field.default != null ? field.default : value;
    return (
      <div className={`field-row ${error ? 'has-error' : ''}`}>
        <label htmlFor={inputId}>{field.label}</label>
        {help && <p id={`${inputId}-help`}>{help}</p>}
        <select
          id={inputId}
          value={selectedValue == null ? '' : String(selectedValue)}
          aria-describedby={describedBy}
          onChange={(event) => {
            const match = field.choices?.find((choice) => String(choice.value) === event.target.value);
            onChange(match?.value ?? null);
          }}
        >
          {!field.required && field.default == null && <option value="">Not configured</option>}
          {field.choices.map((choice) => <option key={String(choice.value)} value={String(choice.value)}>{choice.label}</option>)}
        </select>
        {error && <p className="field-error" id={`${inputId}-error`}>{error}</p>}
      </div>
    );
  }

  const type = field.type === 'integer'
    ? 'number'
    : field.secret
      ? 'password'
      : field.format === 'url'
        ? 'url'
        : field.format === 'datetime-local'
          ? 'datetime-local'
          : 'text';

  return (
    <div className={`field-row ${error ? 'has-error' : ''}`}>
      <label htmlFor={inputId}>{field.label}</label>
      {help && <p id={`${inputId}-help`}>{help}</p>}
      <input
        id={inputId}
        type={type}
        value={value == null ? '' : String(value)}
        min={field.minimum ?? undefined}
        max={field.maximum ?? undefined}
        placeholder={field.placeholder}
        autoComplete={field.secret ? 'new-password' : 'off'}
        aria-describedby={describedBy}
        aria-invalid={Boolean(error)}
        onChange={(event) => onChange(field.type === 'integer' ? Number(event.target.value) : event.target.value)}
      />
      {error && <p className="field-error" id={`${inputId}-error`}>{error}</p>}
    </div>
  );
}

function PluginSelect({
  category,
  plugins,
  selected,
  multiple = false,
  payloadType,
  onChange,
}: {
  category: string;
  plugins: PluginDescriptor[];
  selected: string | string[];
  multiple?: boolean;
  payloadType?: string;
  onChange: (value: string | string[]) => void;
}) {
  if (multiple) {
    const values = Array.isArray(selected) ? selected : [];
    const renderOptions = (options: PluginDescriptor[]) => options.map((plugin) => {
      const name = pluginName(plugin);
      const checked = values.includes(name);
      return (
        <label className="plugin-option" key={plugin.id} title={plugin.id}>
          <input type="checkbox" checked={checked} onChange={() => onChange(checked ? values.filter((item) => item !== name) : [...values, name])} />
          <span><strong>{plugin.name}</strong>{plugin.description && <small>{plugin.description}</small>}</span>
        </label>
      );
    });
    const selectedPlugins = plugins.filter((plugin) => values.includes(pluginName(plugin)));
    const availablePlugins = plugins.filter((plugin) => !values.includes(pluginName(plugin)));
    return (
      <div className="plugin-checklist">
        {selectedPlugins.length > 0 && <section className="plugin-choice-group"><h2>Compiled packages</h2><div>{renderOptions(selectedPlugins)}</div></section>}
        {availablePlugins.length > 0 && <section className="plugin-choice-group"><h2>Available packages</h2><div>{renderOptions(availablePlugins)}</div></section>}
      </div>
    );
  }
  return (
    <div className="segmented-select" role="radiogroup" aria-label={`${category} plugin`}>
      {plugins.map((plugin) => {
        const name = pluginName(plugin);
        const incompatible = category === 'processor'
          && Boolean(payloadType)
          && Boolean(plugin.supportedPayloadTypes)
          && !plugin.supportedPayloadTypes!.includes(payloadType!);
        const supportNote = incompatible
          ? ` Supports ${plugin.supportedPayloadTypes!.join(' or ')} payloads only.`
          : '';
        return (
          <label key={plugin.id} title={incompatible ? supportNote.trim() : undefined}>
            <input type="radio" name={`plugin-${category}`} value={name} checked={selected === name} disabled={incompatible} onChange={() => onChange(name)} />
            <span title={plugin.id}><strong>{plugin.name}</strong>{plugin.description && <small>{plugin.description}{supportNote}</small>}</span>
          </label>
        );
      })}
    </div>
  );
}

function App() {
  const [authenticated, setAuthenticated] = useState(Boolean(accessToken()));
  const [currentUsername, setCurrentUsername] = useState('');
  const [loginUsername, setLoginUsername] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [loginError, setLoginError] = useState('');
  const [loggingIn, setLoggingIn] = useState(false);
  const [showNewUser, setShowNewUser] = useState(false);
  const [newUsername, setNewUsername] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [newUserError, setNewUserError] = useState('');
  const [creatingUser, setCreatingUser] = useState(false);
  const [showPasswordChange, setShowPasswordChange] = useState(false);
  const [currentPassword, setCurrentPassword] = useState('');
  const [changedPassword, setChangedPassword] = useState('');
  const [confirmedPassword, setConfirmedPassword] = useState('');
  const [passwordChangeError, setPasswordChangeError] = useState('');
  const [changingPassword, setChangingPassword] = useState(false);
  const [schema, setSchema] = useState<SchemaDocument>();
  const [config, setConfig] = useState<Configuration>({});
  const [baselineConfig, setBaselineConfig] = useState<Configuration>({});
  const [presets, setPresets] = useState<string[]>([]);
  const [preset, setPreset] = useState('');
  const [section, setSection] = useState<SectionId>('build');
  const [payload, setPayload] = useState<File>();
  const [payloadReference, setPayloadReference] = useState<string>();
  const [fileOptions, setFileOptions] = useState<Record<string, FileOption[]>>({});
  const [fileOptionsLoading, setFileOptionsLoading] = useState<Record<string, boolean>>({});
  const [files, setFiles] = useState<Files>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [artifactAction, setArtifactAction] = useState(false);
  const [downloading, setDownloading] = useState(false);
  const [serverError, setServerError] = useState<RequestError>();
  const [healthy, setHealthy] = useState<boolean>();
  const [history, setHistory] = useState<Artifact[]>([]);
  const [current, setCurrent] = useState<Artifact>();
  const [log, setLog] = useState('');
  const [logTruncated, setLogTruncated] = useState(false);
  const logRef = useRef<HTMLPreElement>(null);
  const runRef = useRef<HTMLElement>(null);
  const pendingErrorFocus = useRef<string | undefined>(undefined);
  const pendingRunFocus = useRef(false);

  const refreshHistory = async () => {
    try {
      const response = await apiFetch('/api/v1/artifacts?limit=8');
      if (response.ok) setHistory((await response.json()).artifacts);
    } catch {
      // The active run remains authoritative when history refresh is temporarily unavailable.
    }
  };

  useEffect(() => {
    const unauthorized = () => {
      setAuthenticated(false);
      setSchema(undefined);
      setServerError(undefined);
    };
    window.addEventListener('veles:unauthorized', unauthorized);
    return () => window.removeEventListener('veles:unauthorized', unauthorized);
  }, []);

  useEffect(() => {
    if (!authenticated) {
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    Promise.all([
      apiFetch('/api/v1/auth/me').then((response) => {
        if (!response.ok) throw new Error('Session expired');
        return response.json() as Promise<{ username: string }>;
      }),
      apiFetch('/api/v1/schema').then((response) => {
        if (!response.ok) throw new Error('Schema unavailable');
        return response.json() as Promise<SchemaDocument>;
      }),
      apiFetch('/api/v1/presets').then((response) => response.json() as Promise<{ presets: string[] }>),
      apiFetch('/api/v1/health').then((response) => response.ok),
      apiFetch('/api/v1/artifacts?limit=8').then((response) => response.json() as Promise<{ artifacts: Artifact[] }>),
    ]).then(async ([userResult, schemaResult, presetResult, healthResult, historyResult]) => {
      if (!active) return;
      setCurrentUsername(userResult.username);
      if (schemaResult.version !== 1) {
        throw new Error(`Unsupported configuration schema version: ${schemaResult.version}`);
      }
      setSchema(schemaResult);
      setSection((currentSection) => schemaResult.categories.some((item) => item.id === currentSection)
        ? currentSection
        : schemaResult.categories[0]?.id ?? currentSection);
      setPresets(presetResult.presets);
      setHealthy(healthResult);
      setHistory(historyResult.artifacts);
      const preferred = presetResult.presets.includes('default') ? 'default' : presetResult.presets[0];
      if (preferred) {
        const response = await apiFetch(`/api/v1/presets/${encodeURIComponent(preferred)}`);
        if (response.ok && active) {
          const nextConfig = (await response.json()).configuration;
          setConfig(nextConfig);
          setBaselineConfig(structuredClone(nextConfig));
          setPreset(preferred);
        } else {
          const nextConfig = initialConfiguration(schemaResult);
          setConfig(nextConfig);
          setBaselineConfig(structuredClone(nextConfig));
        }
      } else {
        const nextConfig = initialConfiguration(schemaResult);
        setConfig(nextConfig);
        setBaselineConfig(structuredClone(nextConfig));
      }
    }).catch((error: Error) => {
      if (active) setServerError({ title: 'Builder unavailable', message: error.message });
    }).finally(() => active && setLoading(false));
    return () => { active = false; };
  }, [authenticated]);

  useEffect(() => {
    if (!authenticated || !schema) return;
    const endpoints = [...new Set(schema.fields.map((field) => field.fileOptionsEndpoint).filter((value): value is string => Boolean(value)))];
    if (!endpoints.length) return;
    let active = true;
    setFileOptionsLoading(Object.fromEntries(endpoints.map((endpoint) => [endpoint, true])));
    void Promise.all(endpoints.map(async (endpoint) => {
      const response = await apiFetch(endpoint);
      if (!response.ok) throw new Error(`File options unavailable: ${endpoint}`);
      const body = await response.json() as { files?: FileOption[] };
      return [endpoint, Array.isArray(body.files) ? body.files : []] as const;
    })).then((entries) => {
      if (active) setFileOptions(Object.fromEntries(entries));
    }).catch(() => {
      if (active) setFileOptions({});
    }).finally(() => {
      if (active) setFileOptionsLoading({});
    });
    return () => { active = false; };
  }, [authenticated, schema]);

  useEffect(() => {
    if (!authenticated || !current) return;
    let cancelled = false;
    let offset = 0;
    let timer: number | undefined;
    setLog('');
    setLogTruncated(false);

    const poll = async () => {
      try {
        // Read status first. Once it is terminal, the worker has flushed its
        // output, so the following log request receives the complete tail.
        const statusResponse = await apiFetch(current.status_url, { cache: 'no-store' });
        if (cancelled) return;
        const next = statusResponse.ok ? await statusResponse.json() as Artifact : undefined;
        if (next) setCurrent(next);

        const logResponse = await apiFetch(`${current.log_url}?offset=${offset}`, { cache: 'no-store' });
        if (cancelled) return;
        if (logResponse.ok) {
          const chunk = await logResponse.text();
          offset = Number(logResponse.headers.get('X-Log-Offset') ?? offset + chunk.length);
          if (chunk) {
            setLog((value) => {
              const updated = value + chunk;
              if (updated.length > MAX_LOG_LENGTH) setLogTruncated(true);
              return updated.slice(-MAX_LOG_LENGTH);
            });
          }
        }
        if (next && (next.status === 'succeeded' || next.status === 'failed' || next.status === 'cancelled')) {
          await refreshHistory();
          return;
        }
        timer = window.setTimeout(poll, 1000);
      } catch {
        timer = window.setTimeout(poll, 2000);
      }
    };
    void poll();
    return () => {
      cancelled = true;
      if (timer) window.clearTimeout(timer);
    };
  }, [authenticated, current?.id]);

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight;
  }, [log]);

  const dirty = useMemo(
    () => JSON.stringify(config) !== JSON.stringify(baselineConfig)
      || Boolean(payload)
      || Boolean(payloadReference)
      || Object.values(files).some(Boolean),
    [baselineConfig, config, files, payload, payloadReference],
  );
  const readinessErrors = useMemo(
    () => schema ? validateConfiguration(schema, config, payload, files, payloadReference) : {},
    [config, files, payload, payloadReference, schema],
  );
  const sectionErrorCounts = useMemo(() => {
    const counts: Record<SectionId, number> = {};
    if (!schema) return counts;
    schema.categories.forEach(({ id }) => { counts[id] = 0; });
    Object.keys(readinessErrors).forEach((path) => {
      const target = sectionForError(schema, path);
      counts[target] = (counts[target] ?? 0) + 1;
    });
    return counts;
  }, [readinessErrors, schema]);

  useEffect(() => {
    const warnBeforeUnload = (event: BeforeUnloadEvent) => {
      if (!dirty) return;
      event.preventDefault();
      event.returnValue = '';
    };
    window.addEventListener('beforeunload', warnBeforeUnload);
    return () => window.removeEventListener('beforeunload', warnBeforeUnload);
  }, [dirty]);

  useEffect(() => {
    if (!current || !pendingRunFocus.current || !runRef.current) return;
    pendingRunFocus.current = false;
    runRef.current.focus({ preventScroll: true });
    runRef.current.scrollIntoView({ block: 'start' });
  }, [current?.id]);

  useEffect(() => {
    const path = pendingErrorFocus.current;
    if (!path || !schema) return;

    const constraint = schema.constraints.find((candidate) => candidate.errorPath === path);
    const focusField = schema.fields.find((candidate) => candidate.tomlPath === path)
      ?? schema.fields.find((candidate) => candidate.tomlPath !== null && constraint?.paths.includes(candidate.tomlPath));
    const targetId = focusField ? fieldInputId(focusField) : 'section-title';
    const target = document.getElementById(targetId);
    if (!target) return;

    pendingErrorFocus.current = undefined;
    target.focus({ preventScroll: true });
    (target.closest('.field-row') ?? target).scrollIntoView({ block: 'center' });
  }, [errors, schema, section]);

  const pluginsByCategory = (category: string) => schema?.plugins.filter((plugin) => plugin.category === category) ?? [];
  const activeFields = schema?.fields.filter((field) => fieldIsActive(field, config, schema)) ?? [];
  const fieldsFor = (owner: string) => activeFields.filter((field) => field.owner === owner);
  const visibleSections = schema?.categories ?? [];

  const changeField = (field: FieldDescriptor, value: unknown) => {
    if (!field.tomlPath) return;
    setConfig((currentConfig) => setPath(currentConfig, field.tomlPath!, value));
    setErrors((currentErrors) => {
      const next = { ...currentErrors };
      delete next[field.tomlPath!];
      if (field.tomlPath === 'build.payload_type') delete next['plugins.processor'];
      schema?.constraints
        .filter((constraint) => constraint.paths.includes(field.tomlPath!) || constraint.when?.path === field.tomlPath)
        .forEach((constraint) => { delete next[constraint.errorPath]; });
      return next;
    });
  };

  const applyProfile = (nextConfig: Configuration, nextPreset: string) => {
    const payloadPath = getPath(nextConfig, 'payload.path');
    const detectedFormat = detectPayloadFormat(
      typeof payloadPath === 'string' ? payloadPath : undefined,
    );
    const resolvedConfig = detectedFormat
      ? setPath(nextConfig, 'payload.format', detectedFormat)
      : nextConfig;
    setConfig(resolvedConfig);
    setBaselineConfig(structuredClone(resolvedConfig));
    setPreset(nextPreset);
    setFiles({});
    setPayload(undefined);
    setPayloadReference(undefined);
    setErrors({});
  };

  const confirmReplaceProfile = () => !dirty || window.confirm('Discard the unsaved changes in this working profile?');

  const loadPreset = async (name: string) => {
    if (!schema || !confirmReplaceProfile()) return;
    setServerError(undefined);
    if (!name) {
      applyProfile(initialConfiguration(schema), '');
      return;
    }
    try {
      const response = await apiFetch(`/api/v1/presets/${encodeURIComponent(name)}`);
      const body = await response.json();
      if (!response.ok) throw new Error(apiError(body));
      applyProfile(body.configuration, name);
    } catch (error) {
      setServerError({
        title: 'Profile unavailable',
        message: error instanceof Error ? error.message : 'The selected preset could not be loaded.',
      });
    }
  };

  const importProfile = async (file?: File) => {
    if (!file || !confirmReplaceProfile()) return;
    const form = new FormData();
    form.set('profile', file);
    setServerError(undefined);
    try {
      const response = await apiFetch('/api/v1/configuration/import', { method: 'POST', body: form });
      const body = await response.json();
      if (!response.ok) throw new Error(apiError(body));
      applyProfile(body.configuration, '');
    } catch (error) {
      setServerError({
        title: 'Import failed',
        message: error instanceof Error ? error.message : 'The TOML profile could not be imported.',
      });
    }
  };

  const exportProfile = async () => {
    if (!schema) return;
    const form = new FormData();
    form.set('configuration', JSON.stringify(materializeConfiguration(schema, config, files)));
    setServerError(undefined);
    try {
      const response = await apiFetch('/api/v1/configuration/export', { method: 'POST', body: form });
      if (!response.ok) throw new Error(apiError(await response.json()));
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = `${preset || 'veles-profile'}.toml`;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (error) {
      setServerError({
        title: 'Export failed',
        message: error instanceof Error ? error.message : 'The working profile could not be exported.',
      });
    }
  };

  const revertProfile = () => {
    if (!dirty || !window.confirm('Revert every change made to this working profile?')) return;
    setConfig(structuredClone(baselineConfig));
    setFiles({});
    setPayload(undefined);
    setPayloadReference(undefined);
    setErrors({});
    setServerError(undefined);
  };

  const selectSection = (nextSection: SectionId) => {
    setSection(nextSection);
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => window.scrollTo({ top: 0 }));
    });
  };

  const revealValidationError = (path: string) => {
    if (!schema) return;
    setErrors(readinessErrors);
    pendingErrorFocus.current = path;
    setSection(sectionForError(schema, path));
  };

  const showArtifact = (artifact: Artifact) => {
    pendingRunFocus.current = true;
    setCurrent(artifact);
  };

  const runArtifactAction = async (action: 'cancel' | 'retry') => {
    if (!current) return;
    setArtifactAction(true);
    setServerError(undefined);
    try {
      const response = await apiFetch(`/api/v1/artifacts/${current.id}/${action}`, { method: 'POST' });
      const body = await response.json();
      if (!response.ok) throw new Error(apiError(body));
      showArtifact(body as Artifact);
      await refreshHistory();
    } catch (error) {
      setServerError({
        title: action === 'cancel' ? 'Cancellation failed' : 'Retry failed',
        message: error instanceof Error ? error.message : `The build could not be ${action === 'cancel' ? 'cancelled' : 'retried'}.`,
      });
    } finally {
      setArtifactAction(false);
    }
  };

  const downloadArtifact = async () => {
    if (!current?.download_url || downloading) return;
    const artifact = current;
    const downloadPath = current.download_url;
    setDownloading(true);
    setServerError(undefined);
    try {
      const response = await apiFetch(downloadPath);
      if (!response.ok) throw new Error(apiError(await response.json()));
      const filename = responseFilename(response, `${artifact.id}.zip`);
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement('a');
      anchor.href = url;
      anchor.download = filename;
      anchor.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 0);
    } catch (error) {
      setServerError({
        title: 'Download failed',
        message: error instanceof Error ? error.message : 'The output ZIP could not be downloaded.',
      });
    } finally {
      setDownloading(false);
    }
  };

  const submit = async () => {
    if (!schema || submitting || !healthy) return;
    const nextErrors = validateConfiguration(schema, config, payload, files, payloadReference);
    setErrors(nextErrors);
    setServerError(undefined);
    if (Object.keys(nextErrors).length) {
      revealValidationError(Object.keys(nextErrors)[0]);
      return;
    }

    const form = new FormData();
    form.set('configuration', JSON.stringify(materializeConfiguration(schema, config, files)));
    if (payload) form.set('payload', payload);
    if (payloadReference) form.set('payload_reference', payloadReference);
    const attachmentFields: string[] = [];
    Object.entries(files).forEach(([path, file]) => {
      if (!file) return;
      attachmentFields.push(path);
      form.append('attachments', file);
    });
    form.set('attachment_fields', JSON.stringify(attachmentFields));

    setSubmitting(true);
    try {
      const response = await apiFetch('/api/v1/artifacts', { method: 'POST', body: form });
      const body = await response.json();
      if (!response.ok) throw new Error(apiError(body));
      setLog('');
      showArtifact(body as Artifact);
      await refreshHistory();
    } catch (error) {
      setServerError({
        title: 'Build request rejected',
        message: error instanceof Error ? error.message : 'The build could not be queued.',
      });
    } finally {
      setSubmitting(false);
    }
  };

  const login = async (event: FormEvent) => {
    event.preventDefault();
    setLoggingIn(true);
    setLoginError('');
    try {
      const response = await apiFetch('/api/v1/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: loginUsername, password: loginPassword }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(apiError(body));
      setAccessToken(body.access_token);
      setCurrentUsername(body.user.username);
      setLoginPassword('');
      setAuthenticated(true);
    } catch (error) {
      setLoginError(error instanceof Error ? error.message : 'Sign in failed.');
    } finally {
      setLoggingIn(false);
    }
  };

  const logout = async () => {
    try {
      await apiFetch('/api/v1/auth/logout', { method: 'POST' });
    } finally {
      setAccessToken(null);
      setAuthenticated(false);
      setSchema(undefined);
      setCurrentUsername('');
    }
  };

  const closePasswordChange = () => {
    setShowPasswordChange(false);
    setCurrentPassword('');
    setChangedPassword('');
    setConfirmedPassword('');
    setPasswordChangeError('');
  };

  const changePassword = async (event: FormEvent) => {
    event.preventDefault();
    setPasswordChangeError('');
    if (changedPassword !== confirmedPassword) {
      setPasswordChangeError('New passwords do not match.');
      return;
    }
    setChangingPassword(true);
    try {
      const response = await apiFetch('/api/v1/auth/password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ current_password: currentPassword, new_password: changedPassword }),
      });
      if (!response.ok) throw new Error(apiError(await response.json()));
      setAccessToken(null);
      setAuthenticated(false);
      setSchema(undefined);
      setCurrentUsername('');
      closePasswordChange();
    } catch (error) {
      setPasswordChangeError(error instanceof Error ? error.message : 'The password could not be changed.');
    } finally {
      setChangingPassword(false);
    }
  };

  const createUser = async (event: FormEvent) => {
    event.preventDefault();
    setCreatingUser(true);
    setNewUserError('');
    try {
      const response = await apiFetch('/api/v1/users', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: newUsername, password: newPassword }),
      });
      if (!response.ok) throw new Error(apiError(await response.json()));
      setNewUsername('');
      setNewPassword('');
      setShowNewUser(false);
    } catch (error) {
      setNewUserError(error instanceof Error ? error.message : 'The user could not be created.');
    } finally {
      setCreatingUser(false);
    }
  };

  if (!authenticated) {
    return (
      <main className="auth-screen">
        <form className="auth-panel" onSubmit={login}>
          <div><h1>Sign in to Veles</h1><p>Enter your account credentials to continue.</p></div>
          {loginError && <p className="auth-error" role="alert">{loginError}</p>}
          <label>Username<input required autoComplete="username" value={loginUsername} onChange={(event) => setLoginUsername(event.target.value)} /></label>
          <label>Password<input required type="password" autoComplete="current-password" value={loginPassword} onChange={(event) => setLoginPassword(event.target.value)} /></label>
          <button type="submit" disabled={loggingIn}>{loggingIn ? 'Signing in…' : 'Sign in'}</button>
        </form>
      </main>
    );
  }

  if (loading) {
    return <main className="loading-screen"><div className="loading-mark"><span>Resolving build schema…</span></div></main>;
  }

  if (!schema) {
    return <main className="fatal-screen"><h1>Build schema unavailable</h1><p>{serverError?.message || 'Start the deployment API and reload this page.'}</p></main>;
  }

  const summaryCategories = schema.categories.filter((category) => category.selection !== 'none' && category.configPath);
  const readinessEntries = Object.entries(readinessErrors);
  const readinessCount = readinessEntries.length;

  const renderFields = (fields: FieldDescriptor[]) => fields.map((field) => (
    <FieldControl
      key={field.key}
      field={field}
      value={fieldValue(field, config)}
      error={field.tomlPath
        ? errors[field.tomlPath] ?? schema.constraints
          .find((constraint) => constraint.paths.includes(field.tomlPath!) && errors[constraint.errorPath])
          ?.message
        : undefined}
      file={field.format === 'payload-upload' ? payload : field.tomlPath ? files[field.tomlPath] : undefined}
      choices={field.key === 'build.llvm_passes' ? schema.llvmPasses.map((value) => ({ value, label: value.replaceAll('_', ' ') })) : undefined}
      fileOptions={field.fileOptionsEndpoint ? fileOptions[field.fileOptionsEndpoint] : undefined}
      selectedFileOption={field.format === 'payload-upload' ? payloadReference : undefined}
      fileOptionsLoading={field.fileOptionsEndpoint ? Boolean(fileOptionsLoading[field.fileOptionsEndpoint]) : false}
      onChange={(value) => changeField(field, value)}
      onFileOption={(value) => {
        if (field.format !== 'payload-upload') return;
        setPayloadReference(value);
        if (value) setPayload(undefined);
        setConfig((currentConfig) => setPath(
          currentConfig,
          'payload.format',
          detectPayloadFormat(value) ?? null,
        ));
        setErrors((currentErrors) => {
          const next = { ...currentErrors };
          delete next.payload;
          delete next['payload.format'];
          return next;
        });
      }}
      onFile={(file) => {
        if (!field.tomlPath) return;
        if (field.format === 'payload-upload') {
          setPayload(file);
          if (file) setPayloadReference(undefined);
          setConfig((currentConfig) => setPath(
            currentConfig,
            'payload.format',
            detectPayloadFormat(file?.name) ?? null,
          ));
        } else {
          setFiles((currentFiles) => ({ ...currentFiles, [field.tomlPath!]: file }));
        }
        setErrors((currentErrors) => {
          const next = { ...currentErrors };
          delete next[field.format === 'payload-upload' ? 'payload' : field.tomlPath!];
          if (field.format === 'payload-upload') delete next['payload.format'];
          schema.constraints
            .filter((constraint) => constraint.paths.includes(field.tomlPath!) || constraint.when?.path === field.tomlPath)
            .forEach((constraint) => { delete next[constraint.errorPath]; });
          return next;
        });
      }}
    />
  ));

  const activeCategory = visibleSections.find((item) => item.id === section) ?? visibleSections[0];
  const renderCategory = (category: CategoryDescriptor) => {
    const categoryPlugins = pluginsByCategory(category.id);
    const selectedValue = category.configPath ? getPath(config, category.configPath) : undefined;
    const selectedNames = Array.isArray(selectedValue)
      ? selectedValue.map(String)
      : typeof selectedValue === 'string' && selectedValue
        ? [selectedValue]
        : [];
    const coreSectionFields = activeFields.filter((field) => {
      if (field.owner !== 'core') return false;
      return (field.section ?? 'build') === category.id;
    });
    const constraintErrors = schema.constraints.filter(
      (constraint) => errors[constraint.errorPath] && sectionForError(schema, constraint.errorPath) === category.id,
    );

    return (
      <section className="config-section" aria-labelledby="section-title">
        <SectionHeader category={category} />
        {category.selection === 'single' && category.configPath && (
          <PluginSelect
            category={category.id}
            plugins={categoryPlugins}
            selected={selectedNames[0] ?? ''}
            payloadType={typeof getPath(config, 'build.payload_type') === 'string' ? String(getPath(config, 'build.payload_type')) : undefined}
            onChange={(value) => {
              setConfig((currentConfig) => setPath(currentConfig, category.configPath!, value));
              setErrors((currentErrors) => {
                const next = { ...currentErrors };
                delete next[category.configPath!];
                return next;
              });
            }}
          />
        )}
        {category.selection === 'multiple' && category.configPath && (
          <PluginSelect
            category={category.id}
            plugins={categoryPlugins}
            selected={selectedNames}
            multiple
            onChange={(value) => setConfig((currentConfig) => setPath(currentConfig, category.configPath!, value))}
          />
        )}
        {category.selection === 'ordered' && category.configPath && (
          <FieldControl
            field={{ key: category.configPath, tomlPath: category.configPath, owner: 'bootstrap', label: `${category.label} stages`, type: 'array', description: 'Add and order installed transformation plugins.', required: false, secret: false, minimum: null, maximum: null, choices: null, widget: 'ordered-multi-select' }}
            value={selectedNames}
            choices={categoryPlugins.map((plugin) => ({ value: pluginName(plugin), label: plugin.name }))}
            onChange={(value) => setConfig((currentConfig) => setPath(currentConfig, category.configPath!, value))}
            onFile={() => undefined}
          />
        )}
        {category.selection === 'none' && coreSectionFields.length > 0 && (
          <div className="field-stack">{renderFields(coreSectionFields)}</div>
        )}
        {category.selection === 'single' && selectedNames[0] && (() => {
          const sectionFields = [
            ...fieldsFor(`${category.id}.${selectedNames[0]}`),
            ...coreSectionFields,
          ];
          return sectionFields.length > 0
            ? <div className="field-stack">{renderFields(sectionFields)}</div>
            : null;
        })()}
        {(category.selection === 'multiple' || category.selection === 'ordered') && coreSectionFields.length > 0 && (
          <div className="field-stack">{renderFields(coreSectionFields)}</div>
        )}
        {(category.selection === 'multiple' || category.selection === 'ordered') && selectedNames.length > 0 && (
          <div className="plugin-fields">{selectedNames.map((name) => {
            const plugin = schema.plugins.find((item) => item.id === `${category.id}.${name}`);
            const pluginFields = fieldsFor(`${category.id}.${name}`);
            return pluginFields.length ? <section key={name}><h2>{plugin?.name ?? name}</h2><div className="field-stack">{renderFields(pluginFields)}</div></section> : null;
          })}</div>
        )}
        {category.configPath && errors[category.configPath] && (
          <p className="section-error" role="alert">{errors[category.configPath]}</p>
        )}
        {constraintErrors.map((constraint) => <p className="section-error" role="alert" key={constraint.errorPath}>{constraint.message}</p>)}
      </section>
    );
  };

  return (
    <div
      className="app"
      onKeyDown={(event) => {
        if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
          event.preventDefault();
          void submit();
        }
      }}
    >
      <header className="topbar">
        <div className="brand"><strong>Veles</strong></div>
        <div className="topbar-controls">
          <label className="preset-control">
            <span className="visually-hidden">Profile</span>
            <select aria-label="Profile" value={preset} onChange={(event) => void loadPreset(event.target.value)}>
              <option value="">New profile</option>
              {presets.map((name) => <option key={name} value={name}>{name}</option>)}
            </select>
          </label>
          <details className="profile-menu">
            <summary aria-label="Profile actions"><span aria-hidden="true" /></summary>
            <div className="profile-actions">
              <label className="profile-action" htmlFor="import-profile">
                Import TOML
                <input
                  className="visually-hidden"
                  id="import-profile"
                  type="file"
                  accept=".toml,application/toml,text/plain"
                  onChange={(event) => {
                    const file = event.target.files?.[0];
                    event.target.value = '';
                    void importProfile(file);
                  }}
                />
              </label>
              <button type="button" onClick={() => void exportProfile()}>Export TOML</button>
              <button type="button" disabled={!dirty} onClick={revertProfile}>Revert changes</button>
              <hr />
              <span className="signed-in-user">Signed in as {currentUsername}</span>
              <button type="button" onClick={() => { setNewUserError(''); setShowNewUser(true); }}>Add user</button>
              <button type="button" onClick={() => { closePasswordChange(); setShowPasswordChange(true); }}>Change password</button>
              <button type="button" onClick={() => void logout()}>Sign out</button>
            </div>
          </details>
          <span className={`service-state ${healthy ? 'is-healthy' : 'is-offline'}`}><i />{healthy ? 'Online' : 'Unavailable'}</span>
        </div>
      </header>

      {showNewUser && (
        <div className="modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && setShowNewUser(false)}>
          <section className="auth-modal" role="dialog" aria-modal="true" aria-labelledby="new-user-heading">
            <header><h2 id="new-user-heading">Add user</h2><button type="button" aria-label="Close" onClick={() => setShowNewUser(false)}><ActionIcon name="close" /></button></header>
            <form onSubmit={createUser}>
              <p>All users have full access and can add other users.</p>
              {newUserError && <p className="auth-error" role="alert">{newUserError}</p>}
              <label>Username<input required minLength={3} maxLength={64} autoComplete="off" value={newUsername} onChange={(event) => setNewUsername(event.target.value)} /></label>
              <label>Password<input required minLength={12} type="password" autoComplete="new-password" value={newPassword} onChange={(event) => setNewPassword(event.target.value)} /></label>
              <footer><button className="secondary-button" type="button" onClick={() => setShowNewUser(false)}>Cancel</button><button className="modal-primary" type="submit" disabled={creatingUser}>{creatingUser ? 'Creating…' : 'Create user'}</button></footer>
            </form>
          </section>
        </div>
      )}

      {showPasswordChange && (
        <div className="modal-backdrop" role="presentation" onMouseDown={(event) => event.target === event.currentTarget && closePasswordChange()}>
          <section className="auth-modal" role="dialog" aria-modal="true" aria-labelledby="change-password-heading">
            <header><h2 id="change-password-heading">Change password</h2><button type="button" aria-label="Close" onClick={closePasswordChange}><ActionIcon name="close" /></button></header>
            <form onSubmit={changePassword}>
              <p>Changing your password signs you out of every active session.</p>
              {passwordChangeError && <p className="auth-error" role="alert">{passwordChangeError}</p>}
              <label>Current password<input required type="password" autoComplete="current-password" value={currentPassword} onChange={(event) => setCurrentPassword(event.target.value)} /></label>
              <label>New password<input required minLength={12} type="password" autoComplete="new-password" value={changedPassword} onChange={(event) => setChangedPassword(event.target.value)} /></label>
              <label>Confirm new password<input required minLength={12} type="password" autoComplete="new-password" value={confirmedPassword} onChange={(event) => setConfirmedPassword(event.target.value)} /></label>
              <footer><button className="secondary-button" type="button" onClick={closePasswordChange}>Cancel</button><button className="modal-primary" type="submit" disabled={changingPassword}>{changingPassword ? 'Changing…' : 'Change password'}</button></footer>
            </form>
          </section>
        </div>
      )}

      <div className="workspace">
        <aside className="rail" aria-label="Configuration sections">
          <label className="mobile-section-control">
            <span>Configuration section</span>
            <select value={section} onChange={(event) => selectSection(event.target.value as SectionId)}>
              {visibleSections.map((item) => <option key={item.id} value={item.id}>{item.label}{sectionErrorCounts[item.id] ? ` · ${sectionErrorCounts[item.id]} needed` : ''}</option>)}
            </select>
          </label>
          <nav>
            {visibleSections.map((item) => (
              <button
                type="button"
                key={item.id}
                className={section === item.id ? 'is-active' : ''}
                aria-current={section === item.id ? 'page' : undefined}
                aria-label={`${item.label}${sectionErrorCounts[item.id] ? `, ${sectionErrorCounts[item.id]} required input${sectionErrorCounts[item.id] === 1 ? '' : 's'} missing` : ''}`}
                onClick={() => selectSection(item.id)}
              >
                <span className="section-label"><SectionIcon section={item.id} /><span>{item.label}</span></span>
                {sectionErrorCounts[item.id] > 0 && <b>{sectionErrorCounts[item.id]}</b>}
              </button>
            ))}
          </nav>
          <details className="history">
            <summary><span>Recent builds</span>{history.length > 0 && <b>{Math.min(history.length, 5)}</b>}</summary>
            <div>
              {history.length === 0 && <p>No builds yet.</p>}
              {history.slice(0, 5).map((artifact) => (
                <button
                  type="button"
                  key={artifact.id}
                  className={current?.id === artifact.id ? 'is-current' : ''}
                  aria-current={current?.id === artifact.id ? 'true' : undefined}
                  aria-label={`${artifact.status} ${artifact.output_plugin ?? 'artifact'}, ${artifactTime(artifact)}`}
                  onClick={() => showArtifact(artifact)}
                >
                  <i className={`status-dot is-${artifact.status}`} />
                  <span>
                    <strong>{artifact.status} · {artifact.output_plugin ?? 'output'}</strong>
                    <small>{artifact.preset_name ? `${artifact.preset_name} · ` : artifact.profile_source === 'retry' ? 'Retry · ' : ''}{artifactTime(artifact)}</small>
                  </span>
                </button>
              ))}
            </div>
          </details>
        </aside>

        <main className="configuration">
          {serverError && <div className="error-banner" role="alert"><strong>{serverError.title}</strong><pre>{serverError.message}</pre></div>}

          {current && (
            <section className="run-console" ref={runRef} tabIndex={-1} aria-labelledby="run-heading">
              <p className="visually-hidden" aria-live="polite">Build {current.status}: {current.message}</p>
              <header>
                <div><p>Build {current.id.slice(0, 8)} · {current.output_plugin ?? 'artifact'}</p><h2 id="run-heading">{current.message || 'Waiting for status…'}</h2></div>
                <div className="run-heading-actions">
                  <span className={`run-status is-${current.status}`} role="status"><i />{current.status}</span>
                  <button className="console-close" type="button" aria-label="Close build console" onClick={() => setCurrent(undefined)}><ActionIcon name="close" /></button>
                </div>
              </header>
              {logTruncated && <p className="log-notice">Showing the most recent 1 MB of log output.</p>}
              <pre ref={logRef} tabIndex={0}>{log || (current.status === 'queued' ? 'Waiting for the build worker…' : 'No log output.')}</pre>
              <footer>
                <span>{current.preset_name ?? current.profile_source ?? 'working profile'} · {artifactTime(current)}{current.status === 'failed' ? ` · Exit ${current.exit_code ?? 'worker error'}` : ''}</span>
                <div className="run-actions">
                  {(current.status === 'queued' || current.status === 'building') && <button className="secondary-button" type="button" disabled={artifactAction} onClick={() => void runArtifactAction('cancel')}>{artifactAction ? 'Cancelling…' : 'Cancel build'}</button>}
                  {(current.status === 'failed' || current.status === 'cancelled') && <button className="secondary-button" type="button" disabled={artifactAction} onClick={() => void runArtifactAction('retry')}>{artifactAction ? 'Queueing…' : 'Retry build'}</button>}
                  {current.status === 'succeeded' && current.download_url && <button className="download-button" type="button" disabled={downloading} onClick={() => void downloadArtifact()}>{downloading ? 'Downloading…' : 'Download output'}</button>}
                </div>
              </footer>
            </section>
          )}

          {activeCategory && renderCategory(activeCategory)}
        </main>

        <aside className="review" aria-labelledby="review-heading">
          <header><h2 id="review-heading">Resolved profile</h2><p>What the builder will compile.</p></header>
          <dl className="build-chain">
            {summaryCategories.map((category) => {
              const value = getPath(config, category.configPath!);
              const display = Array.isArray(value)
                ? value.length ? value.join(category.selection === 'ordered' ? ' → ' : ', ') : 'none'
                : String(value ?? 'none');
              return <div key={category.id}><dt>{category.label}</dt><dd>{display}</dd></div>;
            })}
          </dl>
          <section className={`readiness ${readinessCount ? 'needs-input' : 'is-ready'}`} aria-labelledby="readiness-heading">
            <header><i /><div><strong id="readiness-heading">{readinessCount ? `${readinessCount} input${readinessCount === 1 ? '' : 's'} needed` : 'Profile ready'}</strong></div></header>
            {readinessCount > 0 && <div className="readiness-links">{readinessEntries.slice(0, 4).map(([path]) => <button type="button" key={path} onClick={() => revealValidationError(path)}>{validationLabel(schema, path)}<ActionIcon name="right" /></button>)}</div>}
          </section>
          <button
            className={`build-button ${readinessCount || !healthy ? 'is-blocked' : 'is-ready'}`}
            type="button"
            title={readinessCount ? 'Complete required inputs before queueing' : healthy ? 'Queue build (Ctrl or Command + Enter)' : 'Builder unavailable'}
            disabled={submitting || !healthy || readinessCount > 0}
            onClick={() => void submit()}
          ><span>{submitting ? 'Queueing build…' : 'Queue build'}</span><ActionIcon name="right" /></button>
          <p className="shortcut-note">Shortcut: Ctrl/⌘ Enter</p>
          <p className="authorization-note">Use only on systems you own or are explicitly authorized to test.</p>
        </aside>
      </div>
    </div>
  );
}

export default App;
