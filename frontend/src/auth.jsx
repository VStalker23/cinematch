import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { api, setCsrfToken } from './api'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null)
  const [loading, setLoading] = useState(true)

  const apply = useCallback((session) => {
    setCsrfToken(session ? session.csrf_token : null)
    setUser(session ? session.user : null)
  }, [])

  useEffect(() => {
    api
      .me()
      .then(apply)
      .catch(() => apply(null))
      .finally(() => setLoading(false))
  }, [apply])

  const value = useMemo(
    () => ({
      user,
      loading,
      login: async (body) => apply(await api.login(body)),
      register: async (body) => apply(await api.register(body)),
      logout: async () => {
        try {
          await api.logout()
        } finally {
          apply(null)
        }
      },
      setUser,
    }),
    [user, loading, apply],
  )
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

// eslint-disable-next-line react-refresh/only-export-components
export const useAuth = () => useContext(AuthContext)
