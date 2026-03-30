# Incident Management Dashboard

A modern, responsive web application for monitoring and managing system incidents. Built with React, Vite, and Tailwind CSS, this dashboard provides real-time visibility into infrastructure alerts with detailed insights, actions, and resolution tracking.

## ✨ Features

### 📊 **Incident List View**

- Clean, scannable list of all incidents
- Color-coded severity badges (Critical, Warning)
- Status indicators (Resolved, Unresolved, In Progress)
- Quick access to key information (App, Team, Timestamp)

### 🔍 **Advanced Filtering**

- Filter by incident status (All, Resolved, Unresolved, In Progress)
- Real-time filter updates
- Incident count display

### 📝 **Detailed Incident View**

- **Insights Section**: Metrics, patterns, and trends analysis
- **Actions Timeline**: Step-by-step troubleshooting actions with results
- **Resolution Summary**: Final outcome and fixes applied
- **Complete Metadata**: Labels, environment details, and pod information
- **Quick Links**: Direct access to runbooks and Grafana dashboards

### 🚀 **Performance & UX**

- Pagination support with "Load More"
- Loading states and error handling
- Responsive design for all screen sizes
- Smooth animations and transitions

## 🛠️ Tech Stack

- **React** 18.x - UI library
- **Vite** - Build tool and dev server
- **Tailwind CSS** - Utility-first CSS framework
- **Lucide React** - Icon library
- **JavaScript (ES6+)** - Programming language

## 📋 Prerequisites

- **Node.js** >= 14.18.0 or >= 16.0.0
- **npm** >= 6.14.0 or **yarn** >= 1.22.0
- Backend API running on `http://0.0.0.0:8000` (or configured endpoint)

## 🚀 Getting Started

### 1. Clone the Repository

```bash
git clone <repository-url>
cd incident-manager
```

### 2. Install Dependencies

```bash
npm install
```

### 3. Configure Environment Variables

Create a `.env` file in the root directory:

```bash
VITE_API_BASE_URL=http://0.0.0.0:8000
```

For different environments:

**Development** (`.env.development`):

```bash
VITE_API_BASE_URL=http://localhost:8000
```

**Production** (`.env.production`):

```bash
VITE_API_BASE_URL=https://api.yourproduction.com
```

### 4. Start Development Server

```bash
npm run dev
```

The application will be available at `http://localhost:5173`

### 5. Build for Production

```bash
npm run build
```

The built files will be in the `dist/` directory.

### 6. Preview Production Build

```bash
npm run preview
```

## 📁 Project Structure

```
incident-manager/
├── src/
│   ├── components/
│   │   ├── UI/
│   │   │   ├── Badge.jsx              # Status/severity badge component
│   │   │   ├── LoadingSpinner.jsx     # Loading indicator
│   │   │   └── ErrorMessage.jsx       # Error display component
│   │   ├── Layout/
│   │   │   └── Header.jsx             # Application header
│   │   ├── Incident/
│   │   │   ├── IncidentCard.jsx       # Individual incident card
│   │   │   ├── IncidentList.jsx       # Incident list container
│   │   │   └── StatusFilter.jsx       # Status filter buttons
│   │   └── IncidentDetail/
│   │       ├── IncidentDetailModal.jsx # Detail view modal
│   │       ├── InsightItem.jsx        # Individual insight display
│   │       ├── ActionItem.jsx         # Action timeline item
│   │       └── ResolutionSummary.jsx  # Resolution display
│   ├── hooks/
│   │   └── useIncidents.js            # Custom hooks for data fetching
│   ├── services/
│   │   └── api.js                     # API service layer
│   ├── data/
│   │   └── mockData.js                # Mock data for development
│   ├── utils/
│   │   └── dateFormatter.js           # Date formatting utilities
│   ├── App.jsx                        # Main application component
│   ├── main.jsx                       # Application entry point
│   └── index.css                      # Global styles with Tailwind
├── public/
├── .env                               # Environment variables (gitignored)
├── .env.example                       # Example environment variables
├── .gitignore
├── index.html
├── package.json
├── vite.config.js
├── tailwind.config.js
├── postcss.config.js
└── README.md
```

## 🔌 API Integration

### Backend Requirements

The application expects a REST API with the following endpoints:

#### 1. **Get Incidents List**

```
GET /alerts/?limit={limit}&status={status}&next_token={token}
```

**Response:**

```json
{
  "items": [
    {
      "incident_id": "inc-27ba8e7b",
      "created_at": "2023-11-25T14:30:00Z",
      "updated_at": "2025-11-25T20:07:44.977042Z",
      "status": "resolved",
      "alert_name": "HighMemoryUsage",
      "severity": "critical",
      "grafana_metadata": {
        "annotations": { ... },
        "labels": { ... }
      }
    }
  ],
  "next_token": "optional-pagination-token"
}
```

#### 2. **Get Incident Details**

```
GET /alerts/{incident_id}
```

**Response:**

```json
{
  "incident_id": "inc-27ba8e7b",
  "status": "resolved",
  "severity": "critical",
  "grafana_metadata": { ... },
  "insights": [ ... ],
  "actions": [ ... ],
  "resolution_summary": "..."
}
```

### CORS Configuration

If running backend separately, enable CORS:

**FastAPI Example:**

```python
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
```

## 🎨 Customization

### Styling

The application uses Tailwind CSS. Customize in `tailwind.config.js`:

```javascript
module.exports = {
  theme: {
    extend: {
      colors: {
        // Add custom colors
      },
    },
  },
}
```

### Adding New Filters

Edit `src/components/Incident/StatusFilter.jsx`:

```javascript
const filters = [
  { value: 'all', label: 'All', icon: AlertCircle },
  { value: 'critical', label: 'Critical Only', icon: AlertTriangle },
  // Add more filters
]
```

## 🧪 Development

### Code Organization Principles

- **Components**: Reusable UI elements in `components/`
- **Hooks**: Custom React hooks for data management
- **Services**: API calls isolated in service layer
- **Utils**: Helper functions and utilities

### Best Practices

1. **Component Modularity**: Each component has a single responsibility
2. **Error Handling**: All API calls wrapped with try-catch
3. **Loading States**: User feedback during async operations
4. **Separation of Concerns**: UI, logic, and data layers separated

## 🐛 Troubleshooting

### Common Issues

**1. API Connection Errors**

```bash
# Check if backend is running
curl http://0.0.0.0:8000/alerts/

# Verify CORS settings
# Check browser console for CORS errors
```

**2. Build Errors**

```bash
# Clear cache and reinstall
rm -rf node_modules package-lock.json
npm cache clean --force
npm install
```

**3. Tailwind Not Working**

```bash
# Ensure tailwind.config.js content paths are correct
# Check that index.css has @tailwind directives
```

**4. Environment Variables Not Loading**

```bash
# Restart dev server after changing .env
# Use VITE_ prefix for all env variables
```

## 📦 Dependencies

### Core

- `react` - ^18.3.1
- `react-dom` - ^18.3.1

### UI & Icons

- `lucide-react` - ^0.263.1
- `tailwindcss` - ^3.4.0

### Build Tools

- `vite` - ^5.0.0
- `@vitejs/plugin-react` - ^4.2.0

---
