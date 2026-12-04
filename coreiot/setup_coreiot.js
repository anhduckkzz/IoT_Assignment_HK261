// Dựng toàn bộ cấu hình CoreIOT cho đồ án (HERA) trên một tài khoản tenant mới.
//
// Cách dùng: đăng nhập app.coreiot.io, mở DevTools (F12) > Console, dán toàn bộ
// file này rồi Enter. Có thể đặt sẵn token mong muốn trước khi dán:
//   window.HERA_TOKEN = "chuoi_token_20_ky_tu";
// Nếu không đặt, CoreIOT tự sinh token (lấy ở Devices > IoT_Assignment_HERA).
//
// Tạo ra: rule chain (T12), device profile + 3 alarm rule (T13), device,
// shared attributes, dashboard (T11). Chạy lại sẽ báo lỗi trùng tên: xóa bản cũ trước.
// Kết quả AI trên gateway (T09) về dưới dạng telemetry ai_status, ai_event,
// ai_score, ai_message (topic local hera/ai/result, gateway đẩy lên).
(async () => {
  const H = {
    "X-Authorization": "Bearer " + localStorage.getItem("jwt_token"),
    "Content-Type": "application/json",
  };
  const api = async (method, url, body) => {
    const r = await fetch(url, { method, headers: H, body: body && JSON.stringify(body) });
    const text = await r.text();
    if (!r.ok) throw new Error(`${method} ${url} -> ${r.status} ${text.slice(0, 300)}`);
    return text ? JSON.parse(text) : null;
  };
  const get = (u) => api("GET", u);
  const post = (u, b) => api("POST", u, b);
  const clone = (o) => JSON.parse(JSON.stringify(o));

  const NAMES = {
    ruleChain: "IoT_Assignment_RuleChain",
    profile: "IoT_Assignment_Profile",
    device: "IoT_Assignment_HERA",
    dashboard: "IoT_Assignment_HERA Dashboard",
  };

  // ---------- 1. Rule chain: bản sao Root Rule Chain + nhánh gas cao bật quạt ----------
  const roots = await get("/api/ruleChains?pageSize=100&page=0");
  const root = roots.data.find((x) => x.root);
  const rootMeta = await get(`/api/ruleChain/${root.id.id}/metadata`);
  const rc = await post("/api/ruleChain", {
    name: NAMES.ruleChain,
    type: "CORE",
    debugMode: false,
    additionalInfo: { description: "HERA: lưu dữ liệu, alarm theo profile, gas vượt ngưỡng thì bật quạt (T12)" },
  });
  const meta = clone(rootMeta);
  meta.ruleChainId = rc.id;
  delete meta.version;
  meta.nodes = meta.nodes.map((n) => {
    const c = { ...n };
    delete c.id;
    delete c.ruleChainId;
    delete c.createdTime;
    return c;
  });
  const idx = (cls) => meta.nodes.findIndex((n) => n.type.endsWith(cls));
  const switchIdx = idx("TbMsgTypeSwitchNode");
  const rpcIdx = idx("TbSendRPCRequestNode");

  // Vùng trễ 100: bật khi gas > ngưỡng, tắt khi gas < ngưỡng - 100
  const head =
    "var th = metadata.shared_gas_threshold != null ? parseDouble(metadata.shared_gas_threshold) : 600.0;\n" +
    "var cur = metadata.cs_fan_state == 'true';\n" +
    "var want = cur ? (msg.gas > th - 100) : (msg.gas > th);\n";
  const filterScript =
    "var auto = metadata.shared_auto_mode == null || metadata.shared_auto_mode == 'true';\n" +
    "if (!auto || msg.gas == null) { return false; }\n" + head + "return want != cur;";
  const transformScript =
    head + "return {msg: {method: 'setStateFAN', params: want}, metadata: metadata, msgType: 'RPC_CALL_FROM_SERVER_TO_DEVICE'};";
  const base = meta.nodes.length;
  meta.nodes.push(
    {
      type: "org.thingsboard.rule.engine.metadata.TbGetAttributesNode",
      name: "Lấy ngưỡng gas và trạng thái quạt",
      singletonMode: false, queueName: null, configurationVersion: 1, debugSettings: null,
      configuration: {
        tellFailureIfAbsent: false, fetchTo: "METADATA",
        clientAttributeNames: ["fan_state"], sharedAttributeNames: ["gas_threshold", "auto_mode"],
        serverAttributeNames: [], latestTsKeyNames: [], getLatestValueWithTs: false,
      },
      additionalInfo: { layoutX: 1000, layoutY: 700 },
    },
    {
      type: "org.thingsboard.rule.engine.filter.TbJsFilterNode",
      name: "Gas vượt ngưỡng, cần đổi trạng thái quạt?",
      singletonMode: false, queueName: null, configurationVersion: 0, debugSettings: null,
      configuration: { scriptLang: "TBEL", jsScript: "return false;", tbelScript: filterScript },
      additionalInfo: { layoutX: 1300, layoutY: 700 },
    },
    {
      type: "org.thingsboard.rule.engine.transform.TbTransformMsgNode",
      name: "Tạo lệnh setStateFAN",
      singletonMode: false, queueName: null, configurationVersion: 0, debugSettings: null,
      configuration: {
        scriptLang: "TBEL", jsScript: "return {msg: msg, metadata: metadata, msgType: msgType};",
        tbelScript: transformScript,
      },
      additionalInfo: { layoutX: 1600, layoutY: 700 },
    },
  );
  meta.connections.push(
    { fromIndex: switchIdx, toIndex: base, type: "Post telemetry" },
    { fromIndex: base, toIndex: base + 1, type: "Success" },
    { fromIndex: base + 1, toIndex: base + 2, type: "True" },
    { fromIndex: base + 2, toIndex: rpcIdx, type: "Success" },
  );
  await post("/api/ruleChain/metadata", meta);
  console.log("[1/5] Rule chain OK");

  // ---------- 2. Device profile + alarm rules (T13) ----------
  const num = (key, op, val, dyn) => ({
    key: { type: "TIME_SERIES", key }, valueType: "NUMERIC", value: null,
    predicate: {
      type: "NUMERIC", operation: op,
      value: {
        defaultValue: val, userValue: null,
        dynamicValue: dyn ? { sourceType: "CURRENT_DEVICE", sourceAttribute: dyn, inherit: false } : null,
      },
    },
  });
  const rule = (conds, details) => ({
    condition: { condition: conds, spec: { type: "SIMPLE" } }, schedule: null, alarmDetails: details, dashboardId: null,
  });
  const alarm = (type, severity, create, clear, details) => ({
    id: crypto.randomUUID(), alarmType: type, propagate: false, propagateToOwner: false,
    propagateToTenant: false, propagateRelationTypes: null,
    createRules: { [severity]: rule([create], details) }, clearRule: rule([clear], null),
  });
  const profile = await post("/api/deviceProfile", {
    name: NAMES.profile,
    description: "HERA: DHT20, MQ2, cảm biến ánh sáng, quạt, relay, đèn RGB",
    type: "DEFAULT", transportType: "DEFAULT", provisionType: "DISABLED",
    defaultRuleChainId: rc.id, defaultQueueName: null,
    profileData: {
      configuration: { type: "DEFAULT" },
      transportConfiguration: { type: "DEFAULT" },
      provisionConfiguration: { type: "DISABLED", provisionDeviceSecret: null },
      alarms: [
        alarm("Gas vượt ngưỡng", "CRITICAL",
          num("gas", "GREATER", 600, "gas_threshold"), num("gas", "LESS_OR_EQUAL", 600, "gas_threshold"),
          "Gas = ${gas}, vượt ngưỡng"),
        alarm("Nhiệt độ cao", "MAJOR",
          num("temperature", "GREATER", 35, "temp_threshold"), num("temperature", "LESS_OR_EQUAL", 35, "temp_threshold"),
          "Nhiệt độ = ${temperature} °C"),
        alarm("Độ ẩm thấp", "WARNING",
          num("humidity", "LESS", 30, null), num("humidity", "GREATER_OR_EQUAL", 30, null),
          "Độ ẩm = ${humidity} %"),
        // T09: AI trên gateway báo bất thường nghiêm trọng (điểm 0..1)
        alarm("AI phát hiện bất thường", "MAJOR",
          num("ai_score", "GREATER_OR_EQUAL", 0.8, null), num("ai_score", "LESS", 0.4, null),
          "AI: ${ai_message} (điểm ${ai_score})"),
      ],
    },
  });
  console.log("[2/5] Device profile OK");

  // ---------- 3. Device + token + shared attributes ----------
  const device = await post("/api/device", {
    name: NAMES.device, label: "HERA Yolo UNO ESP32-S3", deviceProfileId: profile.id,
    additionalInfo: { description: "Thiết bị chính của đồ án IoT" },
  });
  const did = device.id.id;
  if (window.HERA_TOKEN) {
    const cr = await get(`/api/device/${did}/credentials`);
    cr.credentialsId = window.HERA_TOKEN;
    await post("/api/device/credentials", cr);
  }
  await post(`/api/plugins/telemetry/DEVICE/${did}/attributes/SHARED_SCOPE`, {
    gas_threshold: 600, temp_threshold: 35, auto_mode: true,
    telemetry_interval_ms: 5000, rgb_color: "#FFFFFF",
  });
  console.log("[3/5] Device OK");
  // Ghi chú: muốn thêm ô AI vào dashboard đã có sẵn, xem coreiot/README.md.

  // ---------- 4. Dashboard (T11) từ cấu hình mặc định của widget hệ thống ----------
  const defaults = {};
  for (const fqn of ["system.cards.value_card", "system.time_series_chart", "system.single_switch",
                     "system.alarm_widgets.alarms_table"]) {
    const wt = await get(`/api/widgetType?fqn=${fqn}`);
    defaults[fqn] = { type: wt.descriptor.type, config: JSON.parse(wt.descriptor.defaultConfig) };
  }
  const widgets = {}, layout = {};
  const add = (fqn, config, col, row, sizeX, sizeY) => {
    const id = crypto.randomUUID();
    widgets[id] = { id, typeFullFqn: fqn, type: defaults[fqn].type, sizeX, sizeY, row: 0, col: 0, config };
    layout[id] = { sizeX, sizeY, row, col };
  };
  const key = (tmpl, name, label, color, units, decimals) =>
    ({ ...clone(tmpl), name, type: "timeseries", label, color, units, decimals, _hash: Math.random() });
  const deviceDs = (dataKeys) => [{ type: "device", name: "", deviceId: did, dataKeys }];

  const cards = [
    ["temperature", "Nhiệt độ", "°C", "thermostat", "#e53935", 1],
    ["humidity", "Độ ẩm", "%", "water_drop", "#1e88e5", 1],
    ["gas", "Gas (MQ2)", "ppm", "local_fire_department", "#fb8c00", 0],
    ["light", "Ánh sáng", "%", "light_mode", "#fdd835", 0],
  ];
  cards.forEach(([k, label, units, icon, color, dec], i) => {
    const c = clone(defaults["system.cards.value_card"].config);
    c.datasources = deviceDs([key(c.datasources[0].dataKeys[0], k, label, color)]);
    Object.assign(c, { title: label, units, decimals: dec });
    c.settings.icon = icon;
    if (c.settings.iconColor) c.settings.iconColor = { ...c.settings.iconColor, type: "constant", color };
    add("system.cards.value_card", c, i * 6, 0, 6, 3);
  });

  const chart = (title, keys, col) => {
    const c = clone(defaults["system.time_series_chart"].config);
    const tmpl = c.datasources[0].dataKeys[0];
    c.datasources = deviceDs(keys.map(([k, l, color, u, d]) => key(tmpl, k, l, color, u, d)));
    Object.assign(c, { title, showTitle: true, units: "", useDashboardTimewindow: true });
    add("system.time_series_chart", c, col, 3, 12, 7);
  };
  chart("Nhiệt độ và độ ẩm",
    [["temperature", "Nhiệt độ", "#e53935", "°C", 1], ["humidity", "Độ ẩm", "#1e88e5", "%", 1]], 0);
  chart("Gas và ánh sáng",
    [["gas", "Gas", "#fb8c00", "ppm", 0], ["light", "Ánh sáng", "#fdd835", "%", 0]], 12);

  // Cấu hình mặc định của Single Switch không có settings, nên dựng đủ 4 trạng thái.
  const rpc = (method) => ({ method, requestTimeout: 5000, requestPersistent: false, persistentPollingInterval: 1000 });
  const read = (scope, k) => ({
    action: "GET_ATTRIBUTE", defaultValue: false, executeRpc: rpc("getValue"),
    getAttribute: { scope, key: k }, getTimeSeries: { key: "state" },
    getAlarmStatus: { severityList: null, typeList: null },
    dataToValue: { type: "NONE", dataToValueFunction: "return data;", compareToValue: true },
  });
  const write = (val, rpcMethod, attrKey) => ({
    action: rpcMethod ? "EXECUTE_RPC" : "SET_ATTRIBUTE", executeRpc: rpc(rpcMethod || "setValue"),
    setAttribute: { scope: "SHARED_SCOPE", key: attrKey || "state" }, putTimeSeries: { key: "state" },
    valueToData: { type: "CONSTANT", constantValue: val, valueToDataFunction: "return value;" },
  });
  const sw = (title, i, initial, on, off) => {
    const c = clone(defaults["system.single_switch"].config);
    Object.assign(c, { title, showTitle: false, targetDevice: { type: "device", deviceId: did } });
    c.settings = {
      ...c.settings, initialState: initial, onUpdateState: on, offUpdateState: off,
      disabledState: {
        action: "DO_NOTHING", defaultValue: false, getAttribute: { scope: null, key: "state" },
        getTimeSeries: { key: "state" }, dataToValue: { type: "NONE", compareToValue: true, dataToValueFunction: "return data;" },
      },
      layout: "right", showLabel: true, label: title, showIcon: false,
    };
    add("system.single_switch", c, i * 6, 10, 6, 2);
  };
  // Công tắc thiết bị: gửi RPC setStateX, đọc trạng thái từ client attribute x_state
  for (const [title, out, i] of [["Quạt", "FAN", 0], ["Relay", "RELAY", 1], ["Đèn RGB", "RGB", 2]]) {
    sw(title, i, read("CLIENT_SCOPE", out.toLowerCase() + "_state"), write(true, "setState" + out), write(false, "setState" + out));
  }
  // Công tắc chế độ tự động: ghi shared attribute auto_mode cho RuleChain đọc
  sw("Tự động bật quạt theo gas", 3, read("SHARED_SCOPE", "auto_mode"),
     write(true, null, "auto_mode"), write(false, null, "auto_mode"));

  // Kết quả AI trên gateway (T09): trạng thái, sự kiện, điểm bất thường, mô tả
  const aiCards = [
    ["ai_status", "AI: trạng thái", "", "psychology", "#8e24aa", 0],
    ["ai_event", "AI: sự kiện", "", "notifications_active", "#8e24aa", 0],
    ["ai_score", "AI: điểm bất thường", "", "speed", "#8e24aa", 2],
    ["ai_message", "AI: mô tả", "", "info", "#8e24aa", 0],
  ];
  aiCards.forEach(([k, label, units, icon, color, dec], i) => {
    const c = clone(defaults["system.cards.value_card"].config);
    c.datasources = deviceDs([key(c.datasources[0].dataKeys[0], k, label, color)]);
    Object.assign(c, { title: label, units, decimals: dec });
    c.settings.icon = icon;
    if (c.settings.iconColor) c.settings.iconColor = { ...c.settings.iconColor, type: "constant", color };
    add("system.cards.value_card", c, i * 6, 18, 6, 3);
  });

  const at = clone(defaults["system.alarm_widgets.alarms_table"].config);
  at.title = "Cảnh báo";
  at.alarmSource = { ...at.alarmSource, type: "device", name: "", deviceId: did };
  add("system.alarm_widgets.alarms_table", at, 0, 12, 24, 6);

  const dash = await post("/api/dashboard", {
    title: NAMES.dashboard,
    configuration: {
      description: "HERA: giám sát và điều khiển",
      widgets, entityAliases: {}, filters: {},
      timewindow: { realtime: { realtimeType: 0, timewindowMs: 300000, interval: 5000 }, aggregation: { type: "NONE", limit: 1000 } },
      settings: { stateControllerId: "entity", showTitle: false, showDashboardsSelect: true, showEntitiesSelect: true,
                  showDashboardTimewindow: true, showDashboardExport: true, toolbarAlwaysOpen: true },
      states: { default: { name: NAMES.device, root: true,
                           layouts: { main: { widgets: layout, gridSettings: { columns: 24, margin: 10, backgroundColor: "#eeeeee" } } } } },
    },
  });
  console.log("[4/5] Dashboard OK");
  console.log("[5/5] Xong. Dashboard:", `${location.origin}/dashboards/${dash.id.id}`);
  window.HERA_RESULT = { ruleChain: rc.id.id, profile: profile.id.id, device: did, dashboard: dash.id.id };
  return window.HERA_RESULT;
})();
