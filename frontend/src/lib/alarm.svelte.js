// ------ [ALERT STORE] ------
// One alert at a time, with an optional confirmation.
export const alarm = $state({ current: null });

export function raiseAlarm({ title, msg, confirm = null }) {
  alarm.current = { title, msg, confirm };
}

export function clearAlarm() {
  alarm.current = null;
}
