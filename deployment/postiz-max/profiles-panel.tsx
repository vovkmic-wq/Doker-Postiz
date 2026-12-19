'use client';

import { useCallback, useEffect, useState } from 'react';

const CONTRACT_DIGEST = 'sha256:09b3541762dcdca6e3fa5ec58d7b0b6747531f40af7a08838b560d287195da61';
type Instance = { instance_id: string; profile: string; revision: string; profile_state: 'paused';
  polling_state: 'paused' | 'polling'; activation_revision: number; enabled_sources: number };
type ProfileResult = { instance_id: string; revision: string; config: Record<string, any> };
type Activation = { instance_id: string; profile_revision: string; activation_revision: number;
  state: 'paused' | 'polling'; source_ids: string[] };
type ReserveRow = { reserve_id: string; recipe_id: string; recipe_revision: number; ready_at: string; expires_at: string; state: string };
type SlotRow = { slot_id: string; logical_id: string; schedule_at: string; timezone: string; targets: {platform: string; target_id: string}[]; state: string };
type SchedulePage = { instance_id: string; next_cursor: string | null } & (
  { kind: 'reserve'; entries: ReserveRow[] } | { kind: 'slot'; entries: SlotRow[] }
);
const scheduleStates: Record<string,string> = { building: 'В подготовке', ready: 'Готов', reserved: 'Зарезервирован', unknown: 'Требует сверки',
  quarantined: 'В карантине', expired: 'Просрочен', used: 'Использован', sealed: 'Зафиксирован', occupied_unknown: 'Занят до сверки',
  released: 'Освобождён', closed: 'Закрыт' };

type FinanceDigest = {instance_id: string; profile_revision: string; facts_state: 'historical_review' | 'no_batch' | 'rights_review';
  facts: {body: string; fact_count: number; conflict_count: number; evidence_sha256: string} | null;
  events: {event_id: string; title: string; url: string; source_id: string; event_at: string}[]};
type Binding = { platform: 'max' | 'telegram'; target_id: string; instance_id: string };

function commandId() {
  const bytes = new Uint8Array(16); crypto.getRandomValues(bytes);
  bytes[6] = (bytes[6] & 0x0f) | 0x40; bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

async function request<T>(path: string, method = 'GET', body?: unknown): Promise<T> {
  const response = await fetch(`/api/editorial/${path}`, {
    method, credentials: 'same-origin', cache: 'no-store', redirect: 'error',
    headers: { 'X-Editorial-Contract-Version': '1', 'X-Editorial-Contract-Digest': CONTRACT_DIGEST,
      ...(body === undefined ? {} : { 'Content-Type': 'application/json' }) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok) throw new Error(typeof result?.code === 'string' ? result.code :
    typeof result?.detail?.code === 'string' ? result.detail.code : 'EDITORIAL_SERVICE_UNAVAILABLE');
  return result as T;
}

function starter(profile: string, instanceId: string) {
  return { schema_version: 1, instance_id: instanceId, profile, timezone: 'Europe/Moscow', state: 'paused',
    approval: { mode: 'manual' }, topics: { include: [] as string[], exclude: [] as string[], languages: ['ru', 'en'] }, sources: [] as [],
    pipeline: { translation: 'when_needed', independent_review: 'required' },
    freshness: { poll_interval_seconds: 300, max_publish_age_seconds: 7200 },
    publication: { min_delivery_interval_seconds: 3600, missed_slot_policy: 'skip', route_mode: 'independent', targets: [] as [] },
    media: { mode: 'none', image_generation_enabled: false, video_generation_enabled: false },
    budgets: { max_parallel_preparations: 1, max_repair_attempts: 0 }, profile_options: {} };
}

export function ProfileInstancesPanel({ instanceId, profile }: { instanceId: string; profile: string }) {
  const [instances, setInstances] = useState<Instance[]>([]), [bindings, setBindings] = useState<Binding[]>([]);
  const [selected, setSelected] = useState(instanceId), [record, setRecord] = useState<ProfileResult | null>(null);
  const [activation, setActivation] = useState<Activation | null>(null), [json, setJson] = useState('');
  const [newId] = useState(instanceId), [newProfile] = useState(profile);
  const [targetPlatform, setTargetPlatform] = useState<'max' | 'telegram'>('max'), [targetId, setTargetId] = useState('');
  const [sourceIds, setSourceIds] = useState<string[]>([]), [error, setError] = useState(''), [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);

  const [digest, setDigest] = useState<FinanceDigest | null>(null);
  async function loadFinanceDigest() {
    setDigest(null);
    setDigest(await request<FinanceDigest>(`profile-instances/${encodeURIComponent(instanceId)}/finance-digest`));
  }
  const [schedule, setSchedule] = useState<SchedulePage | null>(null);
  async function loadSchedule(kind: 'slot' | 'reserve', cursor?: string | null) {
    setSchedule(null);
    const next = await request<SchedulePage>(`profile-instances/${encodeURIComponent(instanceId)}/recipe-schedule/${kind}` +
      (cursor ? '?cursor=' + encodeURIComponent(cursor) : ''));
    setSchedule(next);
  }

  const refresh = useCallback(async (instanceId = selected) => {
    const [list, targetBindings] = await Promise.all([
      request<Instance[]>('profile-instances'), request<Binding[]>('profile-target-bindings'),
    ]);
    setInstances(list); setBindings(targetBindings);
    if (!instanceId) { setRecord(null); setActivation(null); setJson(''); return; }
    let value: ProfileResult;
    try { value = await request<ProfileResult>(`profile-instances/${encodeURIComponent(instanceId)}`); }
    catch (reason) {
      if (reason instanceof Error && reason.message === 'INSTANCE_UNKNOWN') {
        setSelected(instanceId); setRecord(null); setActivation(null); setJson(''); return;
      }
      throw reason;
    }
    const active = await request<Activation>(`profile-instances/${encodeURIComponent(instanceId)}/activation`);
    setSelected(instanceId); setRecord(value); setActivation(active); setSourceIds(active.source_ids);
    setJson(JSON.stringify(value.config, null, 2));
  }, [selected]);

  useEffect(() => { refresh(instanceId).catch(reason => setError(reason instanceof Error ? reason.message : 'EDITORIAL_SERVICE_UNAVAILABLE')); }, [instanceId, refresh]);

  async function run(action: () => Promise<void>) {
    setBusy(true); setError(''); setNotice('');
    try { await action(); }
    catch (reason) { setError(reason instanceof Error ? reason.message : 'EDITORIAL_SERVICE_UNAVAILABLE'); }
    finally { setBusy(false); }
  }

  return <main style={{ maxWidth: 1050, margin: '32px auto', padding: 24 }}>
    <h1>Экземпляры редакции</h1>
    <p>Эта панель управляет только экземпляром {instanceId}. Настройки остаются на паузе; панель не согласует и не отправляет публикации.</p>
    {error && <p role="alert">Операция не выполнена: {error}</p>}
    {notice && <p role="status">{notice}</p>}
    <section aria-label="Сохранённые экземпляры">
      <label>Экземпляр <select value={selected} disabled><option value={instanceId}>{instanceId} · {profile}
        {instances[0] ? ` · paused · polling: ${instances[0].polling_state}` : ' · не создан'}</option></select></label>
      <button type="button" disabled={busy} onClick={() => run(() => refresh())}>Обновить</button>
    </section>

    <section aria-label="Создать экземпляр">
      <h2>Новый экземпляр</h2>
      <label>ID <input value={newId} readOnly /></label>
      <label>Профиль <input value={newProfile} readOnly /></label>
      <button type="button" disabled={busy || !/^[a-z][a-z0-9-]{2,47}$/.test(newId) || instances.some(item => item.instance_id === newId)}
        onClick={() => run(async () => {
          const config = starter(newProfile, newId);
          const saved = await request<ProfileResult>(`profile-instances/${encodeURIComponent(newId)}`, 'PUT', {
            command_id: commandId(), expected_revision: null, config,
          });
          setNotice(`Создан paused экземпляр ${saved.instance_id}, ревизия ${saved.revision}.`);
          await refresh(saved.instance_id);
        })}>Создать на паузе</button>
    </section>

    {record && <>
      {record.instance_id === instanceId && record.config.profile === 'finance' && <section aria-label="Финансовая сводка">
        <h2>Финансовая сводка</h2>
        <button type="button" disabled={busy} onClick={() => run(loadFinanceDigest)}>Показать сводку</button>
        {digest?.instance_id === instanceId && digest.profile_revision === record.revision && <>
          <h3>События</h3>
          {digest.events.length ? <ul>{digest.events.map(e => <li key={e.event_id}>
            <a href={e.url} rel="noreferrer">{e.title}</a> · {e.source_id} ·
            {' '}{new Date(e.event_at).toLocaleString('ru-RU', {timeZone:'UTC'})} UTC
          </li>)}</ul> : <p>Событий в выбранном периоде нет.</p>}
          <h3>Исторические показатели</h3>
          {digest.facts ? <pre style={{whiteSpace:'pre-wrap'}}>{digest.facts.body}</pre> :
            <p>{digest.facts_state === 'rights_review' ? 'Проверьте права на источники показателей.' :
              'Пакет исторических показателей не подключён.'}</p>}
        </>}
      </section>}
      {record.instance_id === instanceId && record.config.profile === 'recipes' && <section aria-label="Рецептурное расписание">
        <h2>Резерв и расписание</h2>
        <button type="button" disabled={busy} onClick={() => run(() => loadSchedule('slot'))}>Показать слоты</button>
        <button type="button" disabled={busy} onClick={() => run(() => loadSchedule('reserve'))}>Показать резерв</button>
        {schedule?.instance_id === instanceId && <>
          <h3>{schedule.kind === 'slot' ? 'Слоты' : 'Резерв'}</h3>
          {schedule.entries.length === 0 && <p>На этой странице записей нет.</p>}
          {schedule.kind === 'slot' ? <ul>{schedule.entries.map(row => <li key={row.slot_id}>
            <strong>{row.logical_id}</strong> · {new Date(row.schedule_at).toLocaleString('ru-RU', {timeZone:'UTC'})} UTC ·
            {' '}{row.targets.map(t => t.platform.toUpperCase() + ' / ' + t.target_id).join(', ')} · {scheduleStates[row.state]}
          </li>)}</ul> : <ul>{schedule.entries.map(row => <li key={row.reserve_id}>
            <strong>{row.recipe_id}</strong> · ревизия {row.recipe_revision} · {scheduleStates[row.state]} ·
            {' '}до {new Date(row.expires_at).toLocaleString('ru-RU', {timeZone:'UTC'})} UTC
          </li>)}</ul>}
          {schedule.next_cursor && <button type="button" disabled={busy}
            onClick={() => run(() => loadSchedule(schedule.kind, schedule.next_cursor))}>Следующая страница</button>}
        </>}
      </section>}
      <section aria-label="Редакция профиля">
        <h2>{record.instance_id} · {record.config.profile} · revision {record.revision}</h2>
        <label style={{ display: 'block' }}>JSON конфигурации (state=paused, approval=manual)
          <textarea value={json} disabled={busy || activation?.state === 'polling'} onChange={event => setJson(event.target.value)}
            rows={24} spellCheck={false} style={{ display: 'block', width: '100%', fontFamily: 'monospace' }} />
        </label>
        <button type="button" disabled={busy || activation?.state === 'polling'} onClick={() => run(async () => {
          const config = JSON.parse(json);
          if (config.instance_id !== record.instance_id || config.state !== 'paused' || config.approval?.mode !== 'manual') {
            throw new Error('EDITORIAL_PROFILE_REQUEST_INVALID');
          }
          const saved = await request<ProfileResult>(`profile-instances/${encodeURIComponent(record.instance_id)}`, 'PUT', {
            command_id: commandId(), expected_revision: record.revision, config,
          });
          setNotice(`Сохранена ревизия ${saved.revision}; экземпляр остался на паузе.`); await refresh(record.instance_id);
        })}>Сохранить новую ревизию</button>
      </section>

      <section aria-label="Сбор источников">
        <h2>Сбор источников</h2>
        <p>Сбор разрешает только fetch указанных источников; подготовка и публикация этим переключателем не включаются.</p>
        <p>Состояние: {activation?.state ?? 'неизвестно'} · revision {activation?.activation_revision ?? 0}</p>
        {(record.config.sources || []).map((source: any) => <label key={source.source_id} style={{ display: 'block' }}>
          <input type="checkbox" checked={sourceIds.includes(source.source_id)} disabled={busy || source.rights?.status !== 'verified' || !(source.rights?.allowed_uses || []).some((use: string) => ['summary', 'full_translation', 'full_repost'].includes(use))}
            onChange={event => setSourceIds(current => event.target.checked ? [...new Set([...current, source.source_id])] : current.filter(id => id !== source.source_id))} />
          {source.source_id} · права: {source.rights?.status ?? 'unknown'} · выключен в профиле
        </label>)}
        <button type="button" disabled={busy || activation?.state === 'polling' || sourceIds.length === 0}
          onClick={() => run(async () => {
            await request(`profile-instances/${encodeURIComponent(record.instance_id)}/activation`, 'PUT', {
              schema: 'SourcePollActivationCommand/v1', command_id: commandId(),
              expected_profile_revision: record.revision, expected_activation_revision: activation?.activation_revision ?? 0,
              state: 'polling', source_ids: sourceIds,
            }); setNotice('Разрешён только сбор выбранных источников.'); await refresh(record.instance_id);
          })}>Разрешить сбор выбранных источников</button>
        <button type="button" disabled={busy || activation?.state !== 'polling'} onClick={() => run(async () => {
          await request(`profile-instances/${encodeURIComponent(record.instance_id)}/activation`, 'PUT', {
            schema: 'SourcePollActivationCommand/v1', command_id: commandId(),
            expected_profile_revision: record.revision, expected_activation_revision: activation?.activation_revision ?? 0,
            state: 'paused', source_ids: [],
          }); setNotice('Сбор поставлен на паузу.'); await refresh(record.instance_id);
        })}>Поставить сбор на паузу</button>
      </section>
    </>}

    <section aria-label="Единоличное владение адресатами">
      <h2>Владение адресатами</h2>
      <p>Один физический MAX/Telegram адресат можно закрепить только за одним экземпляром. Смена владельца не поддерживается.</p>
      <ul>{bindings.map(binding => <li key={`${binding.platform}:${binding.target_id}`}>{binding.platform} · {binding.target_id} → {binding.instance_id}</li>)}</ul>
      <label>Площадка <select value={targetPlatform} onChange={event => setTargetPlatform(event.target.value as 'max' | 'telegram')}><option value="max">MAX</option><option value="telegram">Telegram</option></select></label>
      <label>ID адресата <input value={targetId} maxLength={256} onChange={event => setTargetId(event.target.value)} /></label>
      <button type="button" disabled={busy || !selected || !targetId.trim() || bindings.some(item => item.platform === targetPlatform && item.target_id === targetId.trim())}
        onClick={() => run(async () => {
          await request('profile-target-bindings', 'POST', { command_id: commandId(), platform: targetPlatform,
            target_id: targetId.trim(), instance_id: selected });
          setTargetId(''); setNotice('Адресат закреплён за экземпляром.'); await refresh(selected);
        })}>Закрепить за выбранным экземпляром</button>
      <p>Привязка адресата сама по себе не создаёт approval и не разрешает отправку.</p>
    </section>
  </main>;
}
