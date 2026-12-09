// Shared UI constants used across pages.

export const BIZ_META = {
  petrol_bunk:          { icon: '⛽', name: 'Petrol Bunk' },
  retail_store:         { icon: '🛒', name: 'Retail Store' },
  electronics_showroom: { icon: '📱', name: 'Electronics Showroom' },
  pharmacy:             { icon: '💊', name: 'Pharmacy' },
  mall_management:      { icon: '🏢', name: 'Mall Management' },
  warehouse:            { icon: '📦', name: 'Warehouse' },
  small_office:         { icon: '🏛️', name: 'Small Office' },
}

export const SUG_CONFIG = {
  Hike:           { color: 'text-green-600',  bg: 'hover:bg-green-50 hover:border-green-200',  dot: 'bg-green-500',  icon: '📈', badge: 'bg-green-100 text-green-700'  },
  Retain:         { color: 'text-yellow-600', bg: 'hover:bg-yellow-50 hover:border-yellow-200',dot: 'bg-yellow-500', icon: '⚖️', badge: 'bg-yellow-100 text-yellow-700' },
  'Under Review': { color: 'text-red-600',    bg: 'hover:bg-red-50 hover:border-red-200',      dot: 'bg-red-500',    icon: '⚠️', badge: 'bg-red-100 text-red-700'      },
}

export const titleCase = s =>
  (s || '').replace(/_/g, ' ').replace(/\b\w/g, c => c.toUpperCase())
