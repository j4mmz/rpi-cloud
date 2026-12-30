// ------ [SVELTE CONFIGURATION] ------
// Hides three accessibility warnings: backdrops and rows react to clicks, and the same action is always
// available from the keyboard.
const PANEL_CLICKS = new Set([
  'a11y_click_events_have_key_events',
  'a11y_no_noninteractive_element_interactions',
  'a11y_no_static_element_interactions'
]);

export default {
  compilerOptions: {
    warningFilter: (warning) => !PANEL_CLICKS.has(warning.code)
  }
};
