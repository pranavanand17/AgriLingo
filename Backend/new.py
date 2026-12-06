:root {
  color-scheme: dark;
  font-family: Arial, sans-serif;
  color: #edf5ee;
  background: #101713;
}

* {
  box-sizing: border-box;
}

body {
  margin: 0;
  min-width: 320px;
  min-height: 100vh;
  background:
    radial-gradient(ellipse at 10% 0%, #243d2d 0, transparent 38%),
    #101713;
}

button,
input {
  font: inherit;
}

.page {
  max-width: 1050px;
  margin: 0 auto;
  padding: 28px 16px 50px;
}

.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16px;
  margin-bottom: 22px;
}

.header h1 {
  margin: 0;
  font-size: clamp(30px, 5vw, 46px);
}

.header p {
  margin: 6px 0 0;
  color: #9fb09f;
}

.badge {
  padding: 7px 12px;
  border: 1px solid #66504a;
  border-radius: 999px;
  color: #ffb1a1;
  white-space: nowrap;
}

.badge.connected {
  border-color: #385b3e;
  color: #83e08f;
}

.error {
  margin-bottom: 14px;
  padding: 12px;
  border: 1px solid #80443b;
  border-radius: 10px;
  color: #ffc0b3;
  overflow-wrap: anywhere;
}

.grid {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  gap: 14px;
}

.card {
  min-width: 0;
  padding: 18px;
  border: 1px solid #334536;
  border-radius: 16px;
  background: linear-gradient(145deg, #202d24, #19241d);
  box-shadow: 0 10px 28px #0003;
}

.wide {
  grid-column: 1 / -1;
}

.label {
  color: #9fb09f;
  font-size: 13px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

.card h2 {
  margin: 10px 0;
  font-size: 19px;
}

.reading {
  margin-top: 8px;
  color: #83e08f;
  font-size: clamp(24px, 4vw, 36px);
  font-weight: 700;
  overflow-wrap: anywhere;
}

.unit {
  color: #9fb09f;
  font-size: 14px;
}

.gibberish {
  color: #c3b5ff;
  font-family: ui-monospace, Consolas, monospace;
  overflow-wrap: anywhere;
}

.chat-log {
  min-height: 90px;
  max-height: 240px;
  overflow-y: auto;
  margin: 14px 0;
  padding: 12px;
  border-radius: 10px;
  background: #111a14;
}

.message {
  margin: 8px 0;
  overflow-wrap: anywhere;
}

.message.assistant {
  color: #c3b5ff;
}

.chat-form {
  display: flex;
  gap: 10px;
}

.chat-form input {
  flex: 1;
  min-width: 0;
  padding: 12px;
  border: 1px solid #334536;
  border-radius: 9px;
  color: #edf5ee;
  background: #111a14;
}

.chat-form button {
  padding: 10px 16px;
  border: 0;
  border-radius: 9px;
  color: #102015;
  background: #83e08f;
  font-weight: 700;
  cursor: pointer;
}

.chat-form button:disabled {
  cursor: wait;
  opacity: 0.6;
}

.status p {
  color: #9fb09f;
  overflow-wrap: anywhere;
}

.status strong {
  color: #edf5ee;
}

@media (max-width: 720px) {
  .grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 460px) {
  .header {
    align-items: flex-start;
    flex-direction: column;
  }

  .grid {
    grid-template-columns: 1fr;
  }

  .wide {
    grid-column: auto;
  }

  .chat-form {
    flex-direction: column;
  }
}