/* Shared persistent print-schedule state and amber calendar badges.
 * Reads only the local authenticated bridge; never contacts the printer itself.
 */
(() => {
 "use strict";
 const staticPreview = globalThis.__AD4_STATIC_PREVIEW__ === true;
 const endpoint = "./api/printer/schedule";
 let state = {scheduled: null, notifications: [], unread: 0, server_time: null};
 let refreshPromise = null;
 let pollTimer = null;
 let available = !staticPreview;
 let lastNotificationId = null;
 let firstLoad = true;

 function normalize(value) {
  const source = value && typeof value === "object" ? value : {};
  const scheduled = source.scheduled && typeof source.scheduled === "object" &&
   typeof source.scheduled.id === "string" && typeof source.scheduled.remote_path === "string" &&
   typeof source.scheduled.due_at === "string" ? {
    id: source.scheduled.id,
    remote_path: source.scheduled.remote_path,
    name: String(source.scheduled.name || source.scheduled.remote_path.split("/").pop() || "Scheduled file"),
    due_at: source.scheduled.due_at,
    created_at: source.scheduled.created_at || null,
    selection: source.scheduled.selection && typeof source.scheduled.selection === "object" ?
     {profile: source.scheduled.selection.profile || null,
      host: source.scheduled.selection.host || null} : {profile: null, host: null}
   } : null;
  const notifications = Array.isArray(source.notifications) ? source.notifications
   .filter(item => item && typeof item === "object" && typeof item.id === "string")
   .map(item => ({
    id: item.id,
    kind: String(item.kind || "notice"),
    severity: item.severity === "error" ? "error" : item.severity === "warning" ? "warning" : "info",
    title: String(item.title || "Notification"),
    message: String(item.message || ""),
    created_at: item.created_at || null,
    read: Boolean(item.read)
   })) : [];
  return {
   scheduled,
   notifications,
   unread: notifications.filter(item => !item.read).length,
   server_time: typeof source.server_time === "string" ? source.server_time : null
  };
 }

 function emit(previous = null) {
  if (previous && !firstLoad) {
   const previousIds = new Set(previous.notifications.map(item => item.id));
   const fresh = state.notifications.find(item => !previousIds.has(item.id) && !item.read);
   if (fresh) document.dispatchEvent(new CustomEvent("ad4:schedule-notification", {detail: fresh}));
  }
  firstLoad = false;
  document.dispatchEvent(new CustomEvent("ad4:schedule-state", {detail: state}));
 }

 function schedulePoll() {
  clearTimeout(pollTimer);
  if (staticPreview) return;
  const delay = state.scheduled ? 2000 : 20000;
  pollTimer = setTimeout(() => {
   if (document.hidden) {
    schedulePoll();
    return;
   }
   refresh();
  }, delay);
 }

 async function refresh() {
  if (staticPreview) {
   emit();
   return state;
  }
  if (refreshPromise) return refreshPromise;
  refreshPromise = (async () => {
   try {
    const value = await globalThis.AD4Requests.request(endpoint, {force: true});
    const previous = state;
    state = normalize(value);
    available = true;
    emit(previous);
    return state;
   } catch (error) {
    if (error?.name === "AbortError") return state;
    available = false;
    if (!state.scheduled && !state.notifications.length) {
     const previous = state;
     state = {scheduled: null, notifications: [], unread: 0, server_time: null};
     emit(previous);
    }
    return state;
   } finally {
    refreshPromise = null;
    schedulePoll();
   }
  })();
  return refreshPromise;
 }

 async function mutate(action, payload = {}) {
  if (staticPreview) throw Error("Schedule requires the authenticated server");
  const value = await globalThis.AD4Requests.request(endpoint, {
   method: "POST",
   headers: {"Content-Type": "application/json"},
   body: JSON.stringify({action, ...payload})
  });
  const previous = state;
  state = normalize(value);
  emit(previous);
  schedulePoll();
  return state;
 }

 function ensureBubble(button) {
  if (!button) return;
  button.classList.add("ad4-schedule-host");
  let bubble = button.querySelector(":scope > .ad4-schedule-bubble");
  if (!bubble) {
   bubble = document.createElement("span");
   bubble.className = "ad4-schedule-bubble";
   bubble.setAttribute("aria-hidden", "true");
   bubble.innerHTML = '<span data-ad4-icon="calendar-clock"></span>';
   button.append(bubble);
  }
  globalThis.AD4Icons?.hydrate?.(bubble);
 }

 function removeBubble(button) {
  if (!button) return;
  button.querySelector(":scope > .ad4-schedule-bubble")?.remove();
  if (!button.classList.contains("ad4-schedule-locked")) button.classList.remove("ad4-schedule-host");
 }

 function lock(button, baseDisabled = false, baseTitle) {
  if (!button) return;
  if (baseTitle !== undefined) {
   button.dataset.ad4ScheduleBaseTitle = baseTitle == null ? "" : String(baseTitle);
  }
  const locked = Boolean(state.scheduled);
  if (locked) {
   button.disabled = true;
   button.classList.add("ad4-schedule-locked");
   button.setAttribute("aria-disabled", "true");
   const due = state.scheduled?.due_at ? formatDue(state.scheduled.due_at) : "scheduled time";
   const name = state.scheduled?.name || "job";
   button.title = "Scheduled print: " + name + " · " + due +
    ". Cancel it in Printer before using this action.";
   ensureBubble(button);
  } else {
   button.disabled = Boolean(baseDisabled);
   button.classList.remove("ad4-schedule-locked");
   button.removeAttribute("aria-disabled");
   removeBubble(button);
   if (button.dataset.ad4ScheduleBaseTitle !== undefined) {
    button.title = button.dataset.ad4ScheduleBaseTitle;
   }
  }
 }

 function badge(button, active) {
  if (!button) return;
  if (active) ensureBubble(button);
  else removeBubble(button);
 }

 const twoDigits = value => String(value).padStart(2, "0");

 function localDateValue(date) {
  return twoDigits(date.getDate()) + "/" + twoDigits(date.getMonth() + 1) + "/" +
   String(date.getFullYear()).padStart(4, "0");
 }

 function localTimeValue(date) {
  return twoDigits(date.getHours()) + ":" + twoDigits(date.getMinutes());
 }

 function parseLocalDue(dateValue, timeValue) {
  const input = dateValue.trim();
  const parts = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(input) ||
   /^(\d{2})(\d{2})(\d{4})$/.exec(input);
  if (!parts) return null;
  const [, day, month, year] = parts;
  const due = new Date(`${year}-${month}-${day}T${timeValue}`);
  if (localDateValue(due) !== `${day}/${month}/${year}` || localTimeValue(due) !== timeValue)
   return null;
  return due;
 }

 function formatDue(value) {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? "—" : localDateValue(date) + " " + localTimeValue(date);
 }

 const api = {
  get state() { return state; },
  get scheduled() { return state.scheduled; },
  get notifications() { return state.notifications; },
  get unread() { return state.unread; },
  get available() { return available; },
  isLocked: () => Boolean(state.scheduled),
  refresh,
  mutate,
  lock,
  badge,
  formatDue,
  localDateValue,
  localTimeValue,
  parseLocalDue
 };
 globalThis.AD4Schedule = api;
 if (staticPreview) {
  queueMicrotask(() => emit());
 } else {
  refresh();
  document.addEventListener("visibilitychange", () => {
   if (!document.hidden) refresh();
  });
 }
})();
