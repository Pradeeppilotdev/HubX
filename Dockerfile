FROM node:22-alpine

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci --ignore-scripts

COPY src ./src
COPY routes ./routes

ENV NODE_ENV=production
EXPOSE 3000

CMD ["npm", "run", "desk"]
