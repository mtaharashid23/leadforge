<script setup>
import Toast from 'primevue/toast';
import UpdatePrompt from './components/UpdatePrompt.vue';
</script>

<template>
    <Toast position="bottom-right" />
    <RouterView />
    <UpdatePrompt />
</template>
