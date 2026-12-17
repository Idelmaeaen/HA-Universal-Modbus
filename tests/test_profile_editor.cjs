const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const path = require("node:path");
const { test } = require("node:test");
const { runInNewContext } = require("node:vm");

const editorPath = path.join(__dirname, "../custom_components/universal_modbus/frontend/profile-editor.js");
let Panel;
runInNewContext(readFileSync(editorPath, "utf8"), {
  HTMLElement: class { attachShadow() {} },
  customElements: { define(_tag, panel) { Panel = panel; } },
  FormData: class {
    constructor(form) { this.values = new Map(Object.entries(form.values)); }
    forEach(callback) { this.values.forEach(callback); }
  },
  structuredClone,
});

function editor(send = async ({ profile }) => ({ profile })) {
  const panel = new Panel();
  const entities = [
    { key: "sensor_a", name: "Sensor A", register: 10, options: { 1: "On" } },
    { key: "sensor_b", name: "Sensor B", register: 20 },
  ];
  const requests = [];
  panel._entryId = "hub";
  panel._data = { entries: [{ entry_id: "hub", profile: { entities } }] };
  panel._hass = {
    language: "en",
    connection: {
      sendMessagePromise(message) {
        requests.push(structuredClone(message));
        return send(message);
      },
    },
  };
  panel._render = () => {};
  panel._renderEditor = () => {};

  const dialog = { inert: false, removed: false, remove() { this.removed = true; } };
  const error = { hidden: true, textContent: "" };
  panel.shadowRoot = { querySelector: () => dialog };
  const form = {
    values: { name: "Sensor B", register: "11", options_json: "{}" },
    elements: { namedItem: () => null },
    closest: () => dialog,
    querySelector: () => error,
  };
  return { panel, entities, requests, form, dialog, error };
}

test("duplicating and canceling never saves a profile", () => {
  const { panel, entities, requests, dialog } = editor();
  panel._openEditor(0, true);

  assert.equal(panel._draft.name, "Sensor A copy");
  assert.equal(panel._draft.register, 10);
  assert.notEqual(panel._draft.options, entities[0].options);
  assert.equal(requests.length, 0);

  panel._closeEditor();

  assert.equal(requests.length, 0);
  assert.equal(dialog.removed, true);
  assert.strictEqual(panel._entry.profile.entities, entities);
});

test("saving a duplicate inserts only the final entity after its source", async () => {
  const { panel, entities, requests, form, dialog } = editor();
  panel._openEditor(0, true);

  await panel._saveEntity(form);

  assert.equal(requests.length, 1);
  assert.equal(requests[0].type, "universal_modbus/editor/save");
  const saved = requests[0].profile.entities;
  assert.deepEqual(saved.map(({ key }) => key), ["sensor_a", "sensor_b_2", "sensor_b"]);
  assert.deepEqual(saved[0], entities[0]);
  assert.deepEqual(saved[2], entities[1]);
  assert.equal(saved[1].name, "Sensor B");
  assert.equal(saved[1].register, 11);
  assert.equal(dialog.removed, true);
});

test("a failed save leaves the draft open and permits a retry without a double submission", async () => {
  let rejectSave;
  const firstSave = new Promise((_resolve, reject) => { rejectSave = reject; });
  let attempts = 0;
  const { panel, requests, form, dialog, error } = editor(async ({ profile }) => {
    attempts += 1;
    return attempts === 1 ? firstSave : { profile };
  });
  panel._openEditor(0, true);

  const pending = panel._saveEntity(form);
  await panel._saveEntity(form);
  assert.equal(requests.length, 1);
  rejectSave(new Error("Profile could not be saved"));
  await pending;

  assert.equal(error.textContent, "Profile could not be saved");
  assert.equal(error.hidden, false);
  assert.equal(dialog.removed, false);
  assert.equal(dialog.inert, false);
  assert.equal(panel._entry.profile.entities.length, 2);

  await panel._saveEntity(form);

  assert.equal(requests.length, 2);
  assert.equal(panel._entry.profile.entities.length, 3);
  assert.equal(dialog.removed, true);
});

test("editing an existing entity preserves its key and position", async () => {
  const { panel, requests, form } = editor();
  panel._openEditor(0);

  await panel._saveEntity(form);

  const saved = requests[0].profile.entities;
  assert.deepEqual(saved.map(({ key }) => key), ["sensor_a", "sensor_b"]);
  assert.equal(saved[0].name, "Sensor B");
  assert.equal(saved[0].register, 11);
});
