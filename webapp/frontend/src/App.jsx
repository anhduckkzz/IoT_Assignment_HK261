import React, { useEffect, useState } from 'react';
import Home from './pages/Home';
import Analytics from './pages/Analytics';
import Settings from './pages/Settings';
import FloorPlanPage from './pages/FloorPlanPage';
import Sidebar from './components/layout/Sidebar';
import { getStoredUser } from './services/api';

// Tạo tạm 2 component rỗng cho Devices và Settings để code không bị lỗi
const Devices = () => (
  <div className="p-8 text-2xl font-semibold text-textMain">
    Device Management Coming Soon...
  </div>
);

const DASHBOARD_PAGE_KEY = 'hera_active_page';
const VALID_PAGES = new Set(['home', 'analytics', 'floorplan', 'devices', 'settings']);

const getSavedDashboardPage = () => {
  try {
    const savedPage = localStorage.getItem(DASHBOARD_PAGE_KEY);
    return VALID_PAGES.has(savedPage) ? savedPage : 'home';
  } catch {
    return 'home';
  }
};

const App = () => {
  // No login: the dashboard only displays data (CoreIOT is the main dashboard)
  const user = getStoredUser();
  const [activePage, setActivePage] = useState(getSavedDashboardPage);
  const [isSidebarExpanded, setIsSidebarExpanded] = useState(false);

  useEffect(() => {
    if (!VALID_PAGES.has(activePage)) return;
    try {
      localStorage.setItem(DASHBOARD_PAGE_KEY, activePage);
    } catch {
      // storage unavailable: only the remembered tab is lost
    }
  }, [activePage]);

  const renderPage = () => {
    switch (activePage) {
      case 'analytics':
        return <Analytics />;
      // case 'floorplan':
      //   return <FloorPlanPage />;
      // case 'devices':
      //   return <Devices />;
      // case 'settings':
      //   return <Settings />;
      case 'home':
      default:
        return <Home user={user} />;
    }
  };

  return (
    <div className={`min-h-screen bg-background pb-20 transition-all duration-300 md:pb-0 ${isSidebarExpanded ? 'md:pl-64' : 'pl-0'}`}>
      <Sidebar 
        activePage={activePage} 
        setActivePage={setActivePage} 
        isExpanded={isSidebarExpanded}
        setIsExpanded={setIsSidebarExpanded}
      />
      <main className="min-h-screen w-full overflow-x-hidden">
        {renderPage()}
      </main>
    </div>
  );
};

export default App;
