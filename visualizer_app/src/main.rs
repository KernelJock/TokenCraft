use chrono::Local;
use crossterm::{
    event::{self, Event, KeyCode},
    execute,
    terminal::{disable_raw_mode, enable_raw_mode, EnterAlternateScreen, LeaveAlternateScreen},
};
use ratatui::{
    use backend::CrosstermBackend,
    layout::{Constraint, Direction, Layout},
    style::{Color, Modifier, Style},
    widgets::{Block, Borders, List, ListItem, Paragraph},
    Frame, Terminal,
};
use rusqlite::{Connection, Result};
use std::io;
use std::path::PathBuf;
use std::time::{Duration, Instant};

#[derive(Debug, Clone)]
struct TelemetryEvent {
    timestamp: String,
    event_type: String,
    details: String,
}

struct App {
    events: Vec<TelemetryEvent>,
    should_quit: bool,
}

impl App {
    fn new(db_path: PathBuf) -> Self {
        let mut app = App {
            events: Vec::new(),
            should_quit: false,
        };
        app.refresh_data(db_path);
        app
    }

    fn refresh_data(&mut self, db_path: PathBuf) {
        match self.fetch_events(&db_path) {
            Ok(events) => self.events = events,
            Err(e) => {
                self.events = vec![TelemetryEvent {
                    timestamp: Local::now().format("%H:%M:%S").to_string(),
                    event_type: "ERROR".to_string(),
                    details: format!("Failed to read DB: {}", e),
                }];
            }
        }
    }

    fn fetch_events(&self, _db_path: &PathBuf) -> Result<Vec<TelemetryEvent>, rusqlite::Error> {
        // Expand ~ to the actual home directory
        let home = std::env::var("HOME").expect("Could not find HOME directory");
        let full_path = PathBuf::from(home).join(".tokencraft/telemetry.db");

        let conn = Connection::open(full_path)?;

        // We query for the most recent 20 events.
        // We'll simplify the details for now to ensure it works.
        let mut stmt = conn.prepare(
            "SELECT strftime('%Y-%m-%d %H:%M:%S', datetime(timestamp, 'unixepoch', 'localtime')), event_type,
             'Tokens: ' || COALESCE(prompt_tokens, 0) || '+' || COALESCE(completion_tokens, 0) || ' | CPU: ' || COALESCE(cpu_usage, '0') || '%'
             FROM events ORDER BY timestamp DESC LIMIT 20",
        )?;

        let event_iter = stmt.query_map([], |row| {
            Ok(TelemetryEvent {
                timestamp: row.get(0)?,
                event_type: row.get(1)?,
                details: row.get(2)?,
            })
        })?;

        let mut events = Vec::new();
        for event in event_iter {
            events.push(event?);
        }
        Ok(events)
    }
}

fn main() -> Result<(), Box<dyn std::error::Error>> {
    // Setup terminal
    enable_raw_mode()?;
    let mut stdout = io::stdout();
    execute!(stdout, EnterAlternateScreen)?;
    let backend = CrosstermBackend::new(stdout);
    let mut terminal = Terminal::new(backend)?;

    // Initialize app
    let app_db_path = PathBuf::from(".");
    let mut app = App::new(app_db_path);
    let mut last_tick = Instant::now();

    // Run app loop
    loop {
        terminal.draw(|f| ui(f, &app))?;

        // Check for events
        let tick_rate = Duration::from_millis(500);
        if last_tick.elapsed() >= tick_rate {
            app.refresh_data(PathBuf::from("."));
            last_tick = Instant::now();
        }

        if event::poll(Duration::from_millis(50))? {
            if let Event::Key(key) = event::read()? {
                if key.code == KeyCode::Char('q') {
                    app.should_quit = true;
                }
            }
        }

        if app.should_quit {
            break;
        }
    }

    // Restore terminal
    disable_raw_mode()?;
    execute!(io::stdout(), LeaveAlternateScreen)?;
    terminal.show_cursor()?;

    // ... existing code (line 127)
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use rusqlite::Connection;
    use std::fs;
    use std::path::PathBuf;

    #[test]
    fn test_telemetry_event_parsing_with_mock_db() -> Result<(), Box<dyn std::error::Error>> {
        // Create a temporary database file
        let db_path = PathBuf::from("test_telemetry.db");
        if db_path.exists() {
            fs::remove_file(&db_path)?;
        }

        let conn = Connection::open(&db_path)?;

        // Create the table as expected by the application
        conn.execute(
            "CREATE TABLE events (
                timestamp REAL NOT NULL,
                event_type TEXT NOT NULL,
                prompt_tokens INTEGER,
                completion_tokens INTEGER,
                cpu_usage REAL
            )",
            [],
        )?;

        // Insert mock data
        // timestamp is unix epoch (seconds)
        conn.execute(
            "INSERT INTO events (timestamp, event_type, prompt_tokens, completion_tokens, cpu_usage)
             VALUES (?1, ?2, ?3, ?4, ?5)",
            (1706653200.0, "token_usage", 10, 20, 5.5),
        )?;

        // Verify the SQL logic manually to ensure it works with our schema.
        {
            let mut stmt = conn.prepare(
                "SELECT strftime('%Y-%m-%d %H:%M:%S', datetime(timestamp, 'unixepoch', 'localtime')), event_type,
                 'Tokens: ' || COALESCE(prompt_tokens, 0) || '+' || COALESCE(completion_tokens, 0) || ' | CPU: ' || COALESCE(cpu_usage, '0') || '%'
                 FROM events ORDER BY timestamp DESC LIMIT 20",
            )?;

            let event_iter = stmt.query_map([], |row| {
                Ok(TelemetryEvent {
                    timestamp: row.get(0)?,
                    event_type: row.get(1)?,
                    details: row.get(2)?,
                })
            })?;

            let mut events = Vec::new();
            for event in event_iter {
                events.push(event?);
            }

            assert_eq!(events.len(), 1);
            assert_eq!(events[0].event_type, "token_usage");

            // Since we can't easily predict the exact local time string in a CI/test environment
            // without more complex setup, we'll check for a common characteristic (date format)
            // or just check that it's a non-empty string.
            assert!(!events[0].timestamp.is_empty());
            assert!(events[0].details.contains("Tokens: 10+20"));
            assert!(events[0].details.contains("CPU: 5.5%"));
        }

        // Cleanup
        drop(conn);
        fs::remove_file(db_path)?;

        Ok(())
    }
}

fn ui(f: &mut Frame, app: &App) {
    let chunks = Layout::default()
        .direction(Direction::Vertical)
        .margin(1)
        .constraints([
            Constraint::Length(3),
            Constraint::Min(0),
            Constraint::Length(1),
        ])
        .split(f.size());

    // Title
    let title = Paragraph::new(" TokenCraft Telemetry Monitor (Press 'q' to quit) ")
        .style(
            Style::default()
                .fg(Color::Cyan)
                .add_modifier(Modifier::BOLD),
        )
        .block(Block::default().borders(Borders::ALL));
    f.render_widget(title, chunks[0]);

    // Event List
    let block = Block::default()
        .title(" Recent Events ")
        .borders(Borders::ALL);

    if app.events.is_empty() {
        f.render_widget(Paragraph::new("No events found...").block(block), chunks[1]);
    } else {
        let list_items: Vec<ListItem> = app
            .events
            .iter()
            .map(|e| {
                let style = if e.event_type == "ERROR" {
                    Style::default().fg(Color::Red)
                } else {
                    Style::default().fg(Color::White)
                };
                ListItem::new(format!(
                    "[{}] {:<15} | {}",
                    e.timestamp, e.event_type, e.details
                ))
                .style(style)
            })
            .collect();

        let list = List::new(list_items).block(block).highlight_style(
            Style::default()
                .add_modifier(Modifier::BOLD)
                .fg(Color::Yellow),
        );
        f.render_widget(list, chunks[1]);
    }

    // Footer
    let footer = Paragraph::new(" Monitoring active... ")
        .style(Style::default().fg(Color::DarkGray))
        .block(Block::default().borders(Borders::ALL));
    f.render_widget(footer, chunks[2]);
}
