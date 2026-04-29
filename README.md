# WhatsApp Group Dynamics Analyzer

**Day 01 of the 21-Day Build Challenge**

🔗 **Live:** [gc-analyzer.streamlit.app](https://gc-analyzer.streamlit.app)

---

## What It Does

Upload a WhatsApp group chat export and get a full behavioural breakdown of your group — who drives conversations, who responds to whom, what times the group is most active, and which members have the most influence on discussion threads.

Not a word cloud. Not a message count bar chart. An actual social dynamics map.

---

## Features

- **Influence mapping** — who triggers the most replies and conversation chains
- **Activity heatmaps** — hour-of-day and day-of-week patterns per member
- **Response network** — who talks to whom (directional)
- **Message velocity** — how conversation tempo changes over time
- **Ghost detector** — members who read but rarely respond

---

## Stack

| Tool | Use |
|------|-----|
| Python | Core logic |
| Streamlit | UI and deployment |
| Plotly | All charts |
| Pandas | Data parsing and transformation |

---

## How to Run Locally

```bash
git clone https://github.com/yourusername/21-day-build-challenge
cd day-01-whatsapp-analyzer
pip install -r requirements.txt
streamlit run app.py
```

### Getting Your WhatsApp Export

On WhatsApp → Open any group → Three dots → More → Export chat → Without media → Share the `.txt` file.

> **Note:** WhatsApp export formats vary by phone and region. The parser handles multiple timestamp formats including 12h/24h and DD/MM vs MM/DD.

---

## What I Learned

- WhatsApp chat exports have significant format variance across Android/iOS versions and regions — a robust parser needs to handle at least 4–5 timestamp patterns
- Reply-chain detection (who replied to whom) requires threading logic, not just sequential message ordering
- Streamlit's `file_uploader` with in-memory parsing is cleaner than writing to disk for this use case
