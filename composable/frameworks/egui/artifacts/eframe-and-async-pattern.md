# eframe Background Worker & Virtualized List Pattern

## 1. Purpose

Keep `eframe::App::update` responsive and idle-efficient by running I/O on a background thread, waking the UI via `ctx.request_repaint()`, and virtualizing large lists with `ScrollArea::show_rows`.

## 2. Approved Implementation

```rust
use eframe::egui;
use std::sync::mpsc::{self, Receiver};

enum LoadState {
    Loading,
    Ready(Vec<String>),
    Error(String),
}

pub struct AppShell {
    state: LoadState,
    rx: Receiver<Result<Vec<String>, String>>,
}

impl AppShell {
    pub fn new(cc: &eframe::CreationContext<'_>) -> Self {
        let (tx, rx) = mpsc::channel();
        let ctx = cc.egui_ctx.clone();

        std::thread::spawn(move || {
            // Perform blocking I/O or core work off the UI thread.
            let items = (0..10_000).map(|i| format!("Record #{i}")).collect();
            let _ = tx.send(Ok(items));
            ctx.request_repaint(); // Wake eframe immediately when data arrives.
        });

        Self { state: LoadState::Loading, rx }
    }
}

impl eframe::App for AppShell {
    fn update(&mut self, ctx: &egui::Context, _frame: &mut eframe::Frame) {
        while let Ok(msg) = self.rx.try_recv() {
            self.state = match msg {
                Ok(items) => LoadState::Ready(items),
                Err(err) => LoadState::Error(err),
            };
        }

        egui::TopBottomPanel::top("header").show(ctx, |ui| {
            ui.heading("Records");
        });

        egui::CentralPanel::default().show(ctx, |ui| match &self.state {
            LoadState::Loading => {
                ui.spinner();
            }
            LoadState::Error(err) => {
                ui.colored_label(ui.visuals().error_fg_color, err);
            }
            LoadState::Ready(items) if items.is_empty() => {
                ui.label("No records found.");
            }
            LoadState::Ready(items) => {
                let row_height = ui.text_style_height(&egui::TextStyle::Body) + 6.0;
                egui::ScrollArea::vertical().show_rows(ui, row_height, items.len(), |ui, range| {
                    for idx in range {
                        ui.label(&items[idx]);
                    }
                });
            }
        });
    }
}
```
