# System architecture

```mermaid
flowchart TB
  subgraph Client[Browser layer]
    HTML[HTML templates / SPA-like views]
    CSS[Responsive CSS]
    JS[Vanilla JavaScript + Fetch]
    Charts[Chart.js]
    HTML --- CSS
    HTML --- JS
    JS --- Charts
  end
  subgraph Server[Python application layer]
    HTTP[Threaded Python HTTP server]
    Routes[JSON API routes]
    Auth[Authentication / CSRF / RBAC]
    Services[Appointment, queue, waitlist and analytics services]
    ML[Optional scikit-learn module]
    HTTP --> Routes --> Auth --> Services
    Services --> ML
  end
  subgraph Data[Persistence]
    SQLite[(SQLite)]
    Tables[Users, patients, doctors, departments, slots, appointments, waitlist, notifications]
    SQLite --- Tables
  end
  JS <-->|JSON + session cookie| HTTP
  Services <-->|SQL statements / transactions| SQLite
```

The current implementation deliberately uses only the Python standard library for its web server and database access. The optional prediction module is isolated behind a staff-only API and has a graceful response when scikit-learn is not installed.
