export const localHall = import.meta.env.DEV && import.meta.env.VITE_LOCAL_CREATOR_HALL === "1"

export const hallUrl = localHall ? "http://localhost:3459/covers/hall" : "https://create.ailingtu.cn/covers/hall"
