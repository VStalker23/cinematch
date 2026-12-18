import { Link, Route, Routes } from 'react-router-dom'
import Header from './components/Header'
import { Empty, RequireAuth } from './components/States'
import Admin from './pages/Admin'
import AuthPage from './pages/AuthPage'
import Browse from './pages/Browse'
import Home from './pages/Home'
import MovieDetail from './pages/MovieDetail'
import MyList from './pages/MyList'
import Watch from './pages/Watch'

export default function App() {
  return (
    <>
      <a className="skip" href="#main">Skip to content</a>
      <Header />
      <main id="main" className="container">
        <Routes>
          <Route path="/" element={<Home />} />
          <Route path="/browse" element={<Browse />} />
          <Route path="/movies/:id" element={<MovieDetail />} />
          <Route path="/watch/:id" element={<RequireAuth><Watch /></RequireAuth>} />
          <Route path="/login" element={<AuthPage mode="login" />} />
          <Route path="/register" element={<AuthPage mode="register" />} />
          <Route path="/my-list" element={<RequireAuth><MyList /></RequireAuth>} />
          <Route path="/admin" element={<RequireAuth admin><Admin /></RequireAuth>} />
          <Route path="*" element={<Empty title="Page not found"><Link to="/">Go home</Link></Empty>} />
        </Routes>
      </main>
    </>
  )
}
