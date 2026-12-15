/// Veles artifact builder — operator UI for the "veles" Adaptix service.
///
/// Menu: Veles -> Config    : set the Veles Deployment API URL, username, password
///       Veles -> Generate  : fetch the schema + presets, render the
///                            configuration dialog, upload files and submit the
///                            build; the finished artifact is delivered back
///                            through a save-file dialog.
///
/// The script runs inside the Adaptix client, which cannot make network
/// requests. All network work happens in the server-side service plugin;
/// results arrive in data_handler(data) below. Local files chosen in the
/// dialog are read by the client, sent as base64 to the plugin, and uploaded
/// to the Veles API as real multipart file parts by the plugin.

const SERVICE = "veles";

// Persistent non-modal Veles workspace. Keeping it in Adaptix's bottom dock
// lets packet processing continue while the operator configures an artifact.
let veles_dock = null;
let veles_screen_stack = null;
let veles_screen_buttons = [];
let veles_config_layout = null;
let veles_config_panel = null;
let veles_generate_layout = null;
let veles_generate_panel = null;
let veles_status_id = null;
let veles_status_state = null;
let veles_status_message = null;
let veles_status_log = null;

function InitService() {
    let veles_menu = menu.create_menu("Veles");
    veles_menu.addItem(menu.create_action("Open workspace", function () {
        veles_ensure_workspace();
        veles_select_screen(1);
        ax.service_command(SERVICE, "generate", {});
    }));
    menu.add_main(veles_menu);
}

function data_handler(data) {
    let msg;
    try {
        msg = JSON.parse(data);
    } catch (e) {
        ax.log_error("[veles] received an invalid payload");
        return;
    }

    switch (msg.type) {
        case "config":
            veles_render_config_screen(msg);
            break;
        case "configure_result":
            veles_ensure_workspace();
            veles_select_screen(0);
            if (msg.ok) ax.log("[veles] " + msg.message);
            else {
                ax.show_message("Veles", msg.message);
                ax.log_error("[veles] " + msg.message);
            }
            break;
        case "schema":
            veles_open_generate_workspace(msg.schema, msg.presets || [], msg.file_options || {});
            break;
        case "build_submitted": {
            let artifact = msg.artifact || {};
            veles_ensure_workspace();
            veles_status_log.setText("");
            veles_update_build_status(artifact, artifact.message || "Build queued.");
            veles_select_screen(2);
            ax.log("[veles] build " + artifact.id + " submitted (status: " + artifact.status + ")");
            break;
        }
        case "build_status": {
            let artifact = msg.artifact || {};
            veles_update_build_status(artifact, artifact.message || "Waiting for the next build update.");
            if (artifact.status === "failed" || artifact.status === "cancelled") {
                ax.log_error("[veles] build " + artifact.id + " " + artifact.status + ": " + (artifact.message || "no message"));
            } else {
                ax.log("[veles] build " + artifact.id + " status: " + artifact.status);
            }
            break;
        }
        case "build_log":
            veles_ensure_workspace();
            veles_status_log.appendText("\nBuild log:\n" + (msg.log || "No build log output."));
            ax.log("[veles] build log tail:\n" + msg.log);
            break;
        case "artifact_download_status":
            veles_update_build_status({ id: msg.id, status: msg.status, message: msg.message }, msg.message);
            veles_select_screen(2);
            break;
        case "artifact": {
            veles_update_build_status({ id: msg.id, status: "downloaded", message: "Download complete. Choose where to save the artifact." }, "Download complete.");
            let path = ax.prompt_save_file(msg.filename || "artifact.bin", "Save Veles artifact");
            if (path !== undefined && path !== null && path !== "") {
                if (ax.file_write_binary(path, msg.base64)) {
                    veles_update_build_status({ id: msg.id, status: "saved", message: "Artifact saved to " + path }, "Artifact saved.");
                    ax.log("[veles] artifact saved to " + path);
                    ax.show_message("Veles", "Artifact saved to\n" + path);
                } else {
                    veles_update_build_status({ id: msg.id, status: "save failed", message: "Could not write the artifact to " + path }, "Save failed.");
                    ax.show_message("Veles", "Could not write the artifact to\n" + path);
                }
            } else {
                veles_update_build_status({ id: msg.id, status: "downloaded", message: "Download complete; save was cancelled." }, "Save cancelled.");
            }
            break;
        }
        case "error":
            ax.show_message("Veles", msg.message);
            ax.log_error("[veles] " + msg.message);
            break;
        default:
            ax.log("[veles] unhandled message type: " + msg.type);
    }
}

///
/// generic helpers
///

function veles_clone(value) {
    return JSON.parse(JSON.stringify(value));
}

function veles_get_path(source, path) {
    let parts = path.split(".");
    let current = source;
    for (let i = 0; i < parts.length; i++) {
        if (current === null || current === undefined) return undefined;
        current = current[parts[i]];
    }
    return current;
}

function veles_set_path(target, path, value) {
    let parts = path.split(".");
    let current = target;
    for (let i = 0; i < parts.length - 1; i++) {
        let key = parts[i];
        let child = current[key];
        if (child === null || child === undefined || typeof child !== "object" || Array.isArray(child)) {
            child = {};
            current[key] = child;
        }
        current = child;
    }
    current[parts[parts.length - 1]] = value;
}

function veles_present(value) {
    return value !== undefined && value !== null && value !== "";
}

function veles_plugin_short_id(id) {
    let index = id.indexOf(".");
    return index === -1 ? id : id.substring(index + 1);
}

///
/// Persistent dock shell + screens
///

function veles_ensure_workspace() {
    if (veles_dock !== null) {
        veles_dock.show();
        return;
    }

    veles_screen_stack = form.create_stack();
    veles_screen_buttons = [
        form.create_button("Config"),
        form.create_button("Generate"),
        form.create_button("Build status")
    ];
    for (let i = 0; i < veles_screen_buttons.length; i++) {
        form.connect(veles_screen_buttons[i], "clicked", function () {
            veles_select_screen(i);
            if (i === 0) ax.service_command(SERVICE, "get_config", {});
            else if (i === 1) ax.service_command(SERVICE, "generate", {});
        });
    }

    let screen_bar = form.create_hlayout();
    for (let i = 0; i < veles_screen_buttons.length; i++) screen_bar.addWidget(veles_screen_buttons[i]);
    screen_bar.addWidget(form.create_hspacer());
    let screen_bar_panel = form.create_panel();
    screen_bar_panel.setLayout(screen_bar);

    let config_page = form.create_panel();
    veles_config_layout = form.create_vlayout();
    veles_config_panel = form.create_label("Open Config to load service settings.");
    veles_config_layout.addWidget(veles_config_panel);
    config_page.setLayout(veles_config_layout);

    let generate_page = form.create_panel();
    veles_generate_layout = form.create_vlayout();
    veles_generate_panel = form.create_label("Open Generate to load the schema and presets.");
    veles_generate_layout.addWidget(veles_generate_panel);
    generate_page.setLayout(veles_generate_layout);

    let status_page = form.create_panel();
    let status_layout = form.create_vlayout();
    status_layout.addWidget(form.create_label("Current build"));
    let status_grid = form.create_gridlayout();
    veles_status_id = form.create_label("No active build");
    veles_status_state = form.create_label("Idle");
    veles_status_message = form.create_label("Submit an artifact from Generate to start tracking it here.");
    status_grid.addWidget(form.create_label("Build ID:"), 0, 0, 1, 1);
    status_grid.addWidget(veles_status_id, 0, 1, 1, 1);
    status_grid.addWidget(form.create_label("Status:"), 1, 0, 1, 1);
    status_grid.addWidget(veles_status_state, 1, 1, 1, 1);
    status_grid.addWidget(form.create_label("Message:"), 2, 0, 1, 1);
    status_grid.addWidget(veles_status_message, 2, 1, 1, 1);
    let status_summary = form.create_panel();
    status_summary.setLayout(status_grid);
    status_layout.addWidget(status_summary);
    status_layout.addWidget(form.create_label("Build log"));
    veles_status_log = form.create_textmulti("");
    veles_status_log.setPlaceholder("Polling updates and failure logs will appear here.");
    veles_status_log.setReadOnly(true);
    status_layout.addWidget(veles_status_log);
    status_page.setLayout(status_layout);

    veles_screen_stack.addPage(config_page);
    veles_screen_stack.addPage(generate_page);
    veles_screen_stack.addPage(status_page);

    let root = form.create_vlayout();
    root.addWidget(screen_bar_panel);
    root.addWidget(form.create_hline());
    root.addWidget(veles_screen_stack);

    veles_dock = form.create_ext_dock("veles_workspace", "Veles", "bottom");
    veles_dock.setLayout(root);
    veles_dock.setSize(920, 680);
    veles_select_screen(1);
}

function veles_select_screen(index) {
    veles_ensure_workspace();
    veles_screen_stack.setCurrentIndex(index);
    for (let i = 0; i < veles_screen_buttons.length; i++) {
        veles_screen_buttons[i].setEnabled(i !== index);
    }
    veles_dock.show();
}

function veles_update_build_status(artifact, fallback_message) {
    veles_ensure_workspace();
    let id = artifact.id || "Unknown";
    let state = artifact.status || "Unknown";
    let message = artifact.message || fallback_message || "Waiting for update.";
    veles_status_id.setText(id);
    veles_status_state.setText(state);
    veles_status_message.setText(message);
    veles_status_log.appendText("[" + state + "] " + message);
}

///
/// Config screen
///

function veles_render_config_screen(cfg) {
    veles_ensure_workspace();

    let url_line = form.create_textline(cfg.url || "");
    url_line.setPlaceholder("http://127.0.0.1:8000");
    let user_line = form.create_textline(cfg.username || "");
    user_line.setPlaceholder("Veles username");
    let pass_line = form.create_textline("");
    pass_line.setPlaceholder("Veles password");

    let fields = form.create_gridlayout();
    fields.addWidget(form.create_label("Server URL:"), 0, 0, 1, 1);
    fields.addWidget(url_line, 0, 1, 1, 1);
    fields.addWidget(form.create_label("Username:"), 1, 0, 1, 1);
    fields.addWidget(user_line, 1, 1, 1, 1);
    fields.addWidget(form.create_label("Password:"), 2, 0, 1, 1);
    fields.addWidget(pass_line, 2, 1, 1, 1);
    let fields_panel = form.create_panel();
    fields_panel.setLayout(fields);

    let save_button = form.create_button("Save configuration");
    form.connect(save_button, "clicked", function () {
        ax.service_command(SERVICE, "configure", {
            url: url_line.text().trim(),
            username: user_line.text().trim(),
            password: pass_line.text()
        });
    });
    let actions = form.create_hlayout();
    actions.addWidget(form.create_hspacer());
    actions.addWidget(save_button);
    let actions_panel = form.create_panel();
    actions_panel.setLayout(actions);

    let root = form.create_vlayout();
    root.addWidget(form.create_label("Service configuration"));
    root.addWidget(fields_panel);
    root.addWidget(form.create_label(
        "Credentials are stored on the team server per operator and used to reach the Veles build API."));
    root.addWidget(form.create_vspacer());
    root.addWidget(form.create_hline());
    root.addWidget(actions_panel);
    let panel = form.create_panel();
    panel.setLayout(root);

    if (veles_config_panel !== null) veles_config_panel.setVisible(false);
    veles_config_panel = panel;
    veles_config_layout.addWidget(panel);
    veles_select_screen(0);
}

///
/// Generate workspace (schema-driven, non-modal bottom dock)
///

// Build the widget for one schema field. The returned entry has:
//   kind   : "value" (normal field), "file" (file-upload), "payload" (payload-upload)
//   widget : the Qt widget
//   get()  : value used for the materialized configuration
//   set(v) : apply a preset / default value
// File pickers are registered in the uploads container so their base64
// content can be collected when the dialog is accepted.
function veles_make_field_widget(field, config, uploads, file_options) {
    let current = field.tomlPath ? veles_get_path(config, field.tomlPath) : undefined;
    if (current === undefined) current = field.default;

    if (field.format === "payload-upload") {
        let selector = form.create_selector_file();
        if (field.tomlPath) uploads.put(field.tomlPath, selector);
        let path_value = (typeof current === "string") ? current : undefined;
        let standard_values = [];
        let standard_combo = null;
        let widget = selector;
        let options = field.fileOptionsEndpoint ? (file_options[field.fileOptionsEndpoint] || []) : [];
        if (options.length > 0) {
            standard_combo = form.create_combo();
            standard_combo.addItem("Choose a standard payload...");
            standard_values.push(undefined);
            for (let oi = 0; oi < options.length; oi++) {
                standard_combo.addItem(String(options[oi].label || options[oi].value));
                standard_values.push(String(options[oi].value));
            }
            let layout = form.create_vlayout();
            layout.addWidget(standard_combo);
            layout.addWidget(form.create_label("or choose a local payload"));
            layout.addWidget(selector);
            widget = form.create_panel();
            widget.setLayout(layout);
        }
        return {
            kind: "payload",
            widget: widget,
            pathValue: path_value,
            standardCombo: standard_combo,
            standardValues: standard_values,
            standardValue: function () {
                if (this.standardCombo === null) return undefined;
                let index = this.standardCombo.currentIndex();
                return index >= 0 ? this.standardValues[index] : undefined;
            },
            get: function () { return undefined; },
            set: function (value) {
                if (typeof value === "string") this.pathValue = value;
                if (this.standardCombo !== null) this.standardCombo.setCurrentIndex(0);
            }
        };
    }

    if (field.format === "file-upload") {
        let selector = form.create_selector_file();
        if (field.tomlPath) uploads.put(field.tomlPath, selector);
        let path_value = (typeof current === "string") ? current : undefined;
        return {
            kind: "file",
            widget: selector,
            pathValue: path_value,
            get: function () { return this.pathValue; },
            set: function (value) { if (typeof value === "string") this.pathValue = value; }
        };
    }

    if (field.choices && field.choices.length > 0) {
        let combo = form.create_combo();
        let values = [];
        let selected = 0;
        for (let i = 0; i < field.choices.length; i++) {
            let choice = field.choices[i];
            combo.addItem(String(choice.label));
            values.push(choice.value);
            if (choice.value === current) selected = i;
        }
        combo.setCurrentIndex(selected);
        return {
            kind: "value",
            widget: combo,
            get: function () {
                let index = combo.currentIndex();
                return index >= 0 ? values[index] : undefined;
            },
            set: function (value) {
                for (let i = 0; i < values.length; i++) {
                    if (values[i] === value) {
                        combo.setCurrentIndex(i);
                        return;
                    }
                }
                combo.setCurrentIndex(0);
            }
        };
    }

    if (field.type === "boolean") {
        let check = form.create_check("");
        check.setChecked(current === true);
        return {
            kind: "value",
            widget: check,
            get: function () { return check.isChecked(); },
            set: function (value) { check.setChecked(value === true); }
        };
    }

    if (field.type === "integer") {
        let spin = form.create_spin();
        let min = (field.minimum === null || field.minimum === undefined) ? 0 : field.minimum;
        let max = (field.maximum === null || field.maximum === undefined) ? 2147483647 : field.maximum;
        spin.setRange(min, max);
        let initial = parseInt(current);
        if (isNaN(initial)) initial = min;
        spin.setValue(initial);
        return {
            kind: "value",
            widget: spin,
            get: function () { return spin.value(); },
            set: function (value) {
                let parsed = parseInt(value);
                if (isNaN(parsed)) parsed = min;
                spin.setValue(parsed);
            }
        };
    }

    let line = form.create_textline("");
    if (field.type === "array") {
        line.setPlaceholder("comma-separated values");
    } else if (field.placeholder) {
        line.setPlaceholder(field.placeholder);
    } else if (field.type === "path") {
        line.setPlaceholder("path inside the build environment");
    } else if (field.description) {
        line.setPlaceholder(String(field.description).substring(0, 90));
    }

    if (current !== undefined && current !== null) {
        if (field.type === "array" && Array.isArray(current)) line.setText(current.join(","));
        else line.setText(String(current));
    }

    if (field.type === "array") {
        return {
            kind: "value",
            widget: line,
            get: function () {
                let text = line.text().trim();
                if (text === "") return [];
                return text.split(",")
                    .map(function (item) { return item.trim(); })
                    .filter(function (item) { return item !== ""; });
            },
            set: function (value) {
                if (Array.isArray(value)) line.setText(value.join(","));
                else if (value !== undefined && value !== null) line.setText(String(value));
                else line.setText("");
            }
        };
    }

    return {
        kind: "value",
        widget: line,
        get: function () {
            let text = line.text().trim();
            return text === "" ? undefined : text;
        },
        set: function (value) {
            line.setText(value === undefined || value === null ? "" : String(value));
        }
    };
}

function veles_add_field_rows(fields, entries, uploads) {
    // returns a panel holding a grid of the given fields
    let panel = form.create_panel();
    let grid = form.create_gridlayout();
    panel.setLayout(grid);
    for (let i = 0; i < fields.length; i++) {
        let field = fields[i];
        let entry = veles_make_field_widget(field, entries.config, uploads, entries.fileOptions);
        if (field.tomlPath) entries.byPath[field.tomlPath] = { field: field, entry: entry };
        grid.addWidget(form.create_label(field.label + (field.required ? " *" : "")), i, 0, 1, 1);
        grid.addWidget(entry.widget, i, 1, 1, 1);
    }
    return panel;
}

// The multipart filename for an uploaded attachment. The Veles API keeps only
// the extension (it stores inputs as <field_path><suffix>), so the extension
// must match what the build expects.
function veles_upload_name(field) {
    let ext = "";
    if (field.accept) {
        let first = String(field.accept).split(",")[0].trim();
        if (first !== "") ext = first.indexOf(".") === 0 ? first : "." + first;
    } else if (field.key === "build.shellcode.definition") {
        ext = ".toml"; // provider manifest
    } else {
        ext = ".bin";
    }
    let base = String(field.key || field.tomlPath || "upload").replace(/\./g, "_");
    return base + ext;
}

function veles_open_generate_workspace(schema, presets, file_options) {
    let fields = schema.fields || [];
    let plugins = schema.plugins || [];
    let categories = veles_clone(schema.categories || []);
    categories.sort(function (a, b) { return (a.order || 0) - (b.order || 0); });

    let config = veles_clone(schema.initialConfiguration || {});
    let entries = { config: config, byPath: {}, fileOptions: file_options || {} };
    let uploads = form.create_container();
    let selectors = {}; // category id -> { get, set, update }
    let section_nav = form.create_list();
    let section_stack = form.create_stack();

    for (let ci = 0; ci < categories.length; ci++) {
        let category = categories[ci];

        let cat_plugins = [];
        for (let pi = 0; pi < plugins.length; pi++) {
            if (plugins[pi].id.indexOf(category.id + ".") === 0) cat_plugins.push(plugins[pi]);
        }

        // core fields displayed in this category (mirrors the web frontend)
        let core_fields = [];
        for (let fi = 0; fi < fields.length; fi++) {
            let field = fields[fi];
            if (field.owner !== "core") continue;
            let target = field.section || "build";
            if (target === category.id) core_fields.push(field);
        }

        let page = form.create_panel();
        let vlayout = form.create_vlayout();
        page.setLayout(vlayout);

        vlayout.addWidget(form.create_label(category.title || category.label || category.id));
        if (category.description) {
            vlayout.addWidget(form.create_label(category.description));
        }

        // current selection defaults from the initial configuration
        let selected_defaults = [];
        if (category.configPath) {
            let configured = veles_get_path(config, category.configPath);
            if (Array.isArray(configured)) {
                selected_defaults = configured.map(String);
            } else if (typeof configured === "string" && configured !== "") {
                selected_defaults = [configured];
            } else if (category.default !== null && category.default !== undefined) {
                selected_defaults = Array.isArray(category.default)
                    ? category.default.map(String)
                    : [String(category.default)];
            }
        }

        // plugin selector + per-plugin field groups (visibility follows selection)
        let groupboxes = {};
        let update_visibility = function () {};

        if (category.selection === "single") {
            let combo = form.create_combo();
            let values = [];
            let chosen = 0;
            for (let pi = 0; pi < cat_plugins.length; pi++) {
                let plugin = cat_plugins[pi];
                let short = veles_plugin_short_id(plugin.id);
                combo.addItem(plugin.name || short);
                values.push(short);
                if (short === selected_defaults[0]) chosen = pi;
            }
            if (cat_plugins.length > 0) combo.setCurrentIndex(chosen);
            vlayout.addWidget(combo);

            update_visibility = function () {
                let index = combo.currentIndex();
                let active = index >= 0 ? values[index] : "";
                for (let name in groupboxes) {
                    groupboxes[name].setVisible(name === active);
                }
            };
            selectors[category.id] = {
                get: function () {
                    let index = combo.currentIndex();
                    return index >= 0 && values[index] ? [values[index]] : [];
                },
                set: function (value) {
                    for (let i = 0; i < values.length; i++) {
                        if (values[i] === value) {
                            combo.setCurrentIndex(i);
                            return;
                        }
                    }
                },
                update: update_visibility
            };
            form.connect(combo, "currentTextChanged", update_visibility);
        } else if (category.selection === "multiple" || category.selection === "ordered") {
            let checks = {};
            let check_grid = null;
            let check_panel = null;
            if (category.selection === "multiple") {
                check_panel = form.create_panel();
                check_grid = form.create_gridlayout();
                check_panel.setLayout(check_grid);
            }
            for (let pi = 0; pi < cat_plugins.length; pi++) {
                let plugin = cat_plugins[pi];
                let short = veles_plugin_short_id(plugin.id);
                let check = form.create_check(plugin.name || short);
                check.setChecked(selected_defaults.indexOf(short) !== -1);
                checks[short] = check;
                if (check_grid !== null) check_grid.addWidget(check, Math.floor(pi / 2), pi % 2, 1, 1);
                else vlayout.addWidget(check);
            }
            if (check_panel !== null) vlayout.addWidget(check_panel);
            update_visibility = function () {
                for (let name in groupboxes) {
                    groupboxes[name].setVisible(checks[name] !== undefined && checks[name].isChecked());
                }
            };
            selectors[category.id] = {
                get: function () {
                    let selected = [];
                    for (let pi = 0; pi < cat_plugins.length; pi++) {
                        let short = veles_plugin_short_id(cat_plugins[pi].id);
                        if (checks[short] && checks[short].isChecked()) selected.push(short);
                    }
                    return selected;
                },
                set: function (value) {
                    let names = Array.isArray(value) ? value.map(String) : [];
                    for (let name in checks) {
                        checks[name].setChecked(names.indexOf(name) !== -1);
                    }
                },
                update: update_visibility
            };
            for (let name in checks) {
                form.connect(checks[name], "stateChanged", update_visibility);
            }
        }

        for (let pi = 0; pi < cat_plugins.length; pi++) {
            let plugin = cat_plugins[pi];
            let short = veles_plugin_short_id(plugin.id);

            let plugin_fields = [];
            for (let fi = 0; fi < fields.length; fi++) {
                if (fields[fi].owner === plugin.id) plugin_fields.push(fields[fi]);
            }
            if (plugin_fields.length === 0) continue;

            // Qlementine indents a titled QGroupBox frame by one spacing unit.
            // Keep the heading separate and the box untitled so both share the
            // exact same left edge.
            let group_panel = form.create_panel();
            let group_layout = form.create_vlayout();
            let box = form.create_groupbox("", false);
            box.setPanel(veles_add_field_rows(plugin_fields, entries, uploads));
            group_layout.addWidget(form.create_label(plugin.name || short));
            group_layout.addWidget(box);
            group_panel.setLayout(group_layout);
            groupboxes[short] = group_panel;
            group_panel.setVisible(selected_defaults.indexOf(short) !== -1);
            vlayout.addWidget(group_panel);
        }

        if (core_fields.length > 0) {
            let core_panel = form.create_panel();
            let core_layout = form.create_vlayout();
            let box = form.create_groupbox("", false);
            box.setPanel(veles_add_field_rows(core_fields, entries, uploads));
            core_layout.addWidget(box);
            core_panel.setLayout(core_layout);
            vlayout.addWidget(core_panel);
        }

        update_visibility();

        // Consume all spare vertical space below the settings. Without this,
        // QVBoxLayout may stretch preferred-height controls and distribute
        // gaps between them instead of keeping the form anchored at the top.
        vlayout.addWidget(form.create_vspacer());

        let scroll = form.create_scrollarea();
        scroll.setWidgetResizable(true);
        scroll.setPanel(page);
        section_nav.addItem(category.label || category.id);
        section_stack.addPage(scroll);
    }

    section_nav.setReadOnly(true);
    section_nav.setMenuEnabled(false);
    section_nav.setCurrentRow(0);
    section_stack.setCurrentIndex(0);
    form.connect(section_nav, "currentRowChanged", function (index) {
        if (index < 0 || index >= categories.length) return;
        section_stack.setCurrentIndex(index);
    });

    // preset selector (configurations are preloaded, so applying one is
    // synchronous even while the modal dialog is open)
    let preset_combo = form.create_combo();
    let preset_values = [null];
    preset_combo.addItem("No preset");
    for (let i = 0; i < presets.length; i++) {
        preset_combo.addItem(presets[i].name || ("preset " + (i + 1)));
        preset_values.push(presets[i].configuration || {});
    }

    function veles_apply_preset(cfg) {
        let target = cfg || config;
        for (let ci = 0; ci < categories.length; ci++) {
            let category = categories[ci];
            if (category.configPath && selectors[category.id]) {
                selectors[category.id].set(veles_get_path(target, category.configPath));
            }
        }
        for (let path in entries.byPath) {
            let record = entries.byPath[path];
            let value = veles_get_path(target, path);
            record.entry.set(value === undefined ? record.field.default : value);
        }
        for (let ci = 0; ci < categories.length; ci++) {
            if (selectors[categories[ci].id]) selectors[categories[ci].id].update();
        }
    }
    form.connect(preset_combo, "currentTextChanged", function () {
        let index = preset_combo.currentIndex();
        veles_apply_preset(index >= 0 ? preset_values[index] : null);
    });

    let workspace = form.create_hsplitter();
    workspace.addPage(section_nav);
    workspace.addPage(section_stack);
    workspace.setSizes([176, 744]);

    // Put header controls in their own panel. A single full-height grid gave
    // its fixed rows a share of spare height, producing large blank bands.
    let header_panel = form.create_panel();
    let header_grid = form.create_gridlayout();
    header_grid.addWidget(form.create_label("Preset:"), 0, 0, 1, 1);
    header_grid.addWidget(preset_combo, 0, 1, 1, 1);
    header_panel.setLayout(header_grid);

    let build_button = form.create_button("Build artifact");
    form.connect(build_button, "clicked", function () {
        veles_submit_build(schema, categories, selectors, entries, uploads);
    });
    let action_layout = form.create_hlayout();
    action_layout.addWidget(form.create_hspacer());
    action_layout.addWidget(build_button);
    let action_panel = form.create_panel();
    action_panel.setLayout(action_layout);

    let root = form.create_vlayout();
    root.addWidget(header_panel);
    root.addWidget(workspace);
    root.addWidget(form.create_hline());
    root.addWidget(action_panel);

    let builder_panel = form.create_panel();
    builder_panel.setLayout(root);

    veles_ensure_workspace();
    if (veles_generate_panel !== null) veles_generate_panel.setVisible(false);
    veles_generate_panel = builder_panel;
    veles_generate_layout.addWidget(builder_panel);
    veles_select_screen(1);
}

///
/// Configuration materialization + build submission (mirrors the web frontend)
///

function veles_submit_build(schema, categories, selectors, entries, uploads) {
    let fields = schema.fields || [];

    // plugin selections -> { plugins: {...}, pipeline: {...} }
    let result = {};
    let selected_owners = {};
    for (let ci = 0; ci < categories.length; ci++) {
        let category = categories[ci];
        if (!category.configPath) continue;

        let names = selectors[category.id] ? selectors[category.id].get() : [];
        if (category.selection === "single") {
            veles_set_path(result, category.configPath, names.length > 0 ? names[0] : undefined);
        } else {
            veles_set_path(result, category.configPath, names);
        }
        for (let ni = 0; ni < names.length; ni++) {
            selected_owners[category.id + "." + names[ni]] = true;
        }
    }

    // evaluate visibility conditions against the current widget state
    let temp = veles_clone(schema.initialConfiguration || {});
    for (let path in entries.byPath) {
        let value = entries.byPath[path].entry.get();
        if (value !== undefined) veles_set_path(temp, path, value);
    }
    let field_by_path = {};
    for (let fi = 0; fi < fields.length; fi++) {
        if (fields[fi].tomlPath) field_by_path[fields[fi].tomlPath] = fields[fi];
    }
    function condition_matches(condition) {
        if (!condition) return true;
        let current = veles_get_path(temp, condition.path);
        if (current === undefined) {
            let field = field_by_path[condition.path];
            current = field ? field.default : undefined;
        }
        return condition.operator === "not-equals" ? current !== condition.value : current === condition.value;
    }

    // collect file uploads (base64 content from the file pickers)
    let upload_map = {};
    try {
        upload_map = uploads.toProperty() || {};
    } catch (e) {
        upload_map = {};
    }
    function has_upload(path) {
        return upload_map[path] !== undefined && upload_map[path] !== null && upload_map[path] !== "";
    }

    // required-field check before submitting (the API validates too, but a
    // clear message up front avoids a wasted round trip)
    let missing = [];
    for (let fi = 0; fi < fields.length; fi++) {
        let field = fields[fi];
        if (!field.tomlPath) continue;
        if (field.owner !== "core" && !selected_owners[field.owner]) continue;
        if (!condition_matches(field.visibleWhen)) continue;

        let record = entries.byPath[field.tomlPath];
        if (field.format === "payload-upload") {
            if (field.required && !has_upload(field.tomlPath)
                && !(record && (veles_present(record.entry.pathValue)
                    || veles_present(record.entry.standardValue())))) {
                missing.push(field.label);
            }
            continue;
        }
        if (field.format === "file-upload" && has_upload(field.tomlPath)) continue;

        let value = record ? record.entry.get() : undefined;
        if (value === undefined) value = field.default;
        if (field.required && !veles_present(value)) missing.push(field.label);
    }
    if (missing.length > 0) {
        ax.show_message("Veles", "Please provide the required fields before building:\n\n- " + missing.join("\n- "));
        return;
    }

    // payload + attachments (only for active fields, like the web frontend:
    // uploading a file for a plugin that is not selected would inject a stray
    // path into the configuration server-side)
    let payload_upload = null;
    let payload_reference = undefined;
    let attachments = [];
    for (let path in entries.byPath) {
        let record = entries.byPath[path];
        let field = record.field;
        if (field.owner !== "core" && !selected_owners[field.owner]) continue;
        if (!condition_matches(field.visibleWhen)) continue;
        if (record.entry.kind === "payload" && veles_present(record.entry.standardValue())) {
            payload_reference = record.entry.standardValue();
            continue;
        }
        if (!has_upload(path)) continue;
        if (record.entry.kind === "payload") {
            payload_upload = { name: "payload.bin", base64: upload_map[path] };
        } else if (record.entry.kind === "file") {
            attachments.push({ path: path, name: veles_upload_name(field), base64: upload_map[path] });
        }
    }

    // materialize the configuration (mirrors materializeConfiguration)
    for (let fi = 0; fi < fields.length; fi++) {
        let field = fields[fi];
        if (!field.tomlPath) continue;
        if (field.format === "payload-upload") continue;
        if (field.format === "file-upload" && has_upload(field.tomlPath)) continue; // server injects the path
        if (field.owner !== "core" && !selected_owners[field.owner]) continue;
        if (!condition_matches(field.visibleWhen)) continue;

        let record = entries.byPath[field.tomlPath];
        let value = record ? record.entry.get() : undefined;
        if (value === undefined) value = field.default;
        if (!veles_present(value) && !field.required) continue;
        veles_set_path(result, field.tomlPath, value);
    }

    ax.log("[veles] submitting build with configuration:\n" + JSON.stringify(result, null, 2));
    ax.service_command(SERVICE, "build", {
        configuration: result,
        payload: payload_upload,
        payload_reference: payload_reference,
        attachments: attachments
    });
}
