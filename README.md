# Tasksloth

A lightweight, cross-platform task and project manager for Windows, Linux and Android. Inspired by various Obsidian-based workflows such as [mathisgauthey's](https://github.com/mathisgauthey/obsidian-workflow-template).

Built in Python Flet.

I made this for myself since I was unsatisfied how unconvenient and overtuned Obsidian can be for such use cases. Maybe you'll find it useful too!

# Features

- Simple 3-level organizational framework.
- Support for routines and quantifiable task progress.
- Cross-device sync via GDrive. Keep track of your tasks wherever you are!
- Hub "Today" page that suggests what task to work on next.

# How to use

## Objects

- **Themes** are collections of projects and tasks. You can think of them as a way to organize your task library by contents.
- **Projects** can be created standalone or inside of Themes. They group tasks related to a common goal with an overarching deadline or priority.
- **Tasks** are the most basic Tasksloth object to track the status of your tasks. Highly customizable. They must be created inside a Project or Theme.
- **Drafts** are a basic description of a task that you can turn into a true task later. Useful to quickly jot down to-dos the moment you think about them.

## Task customization

- Due dates and priority brackets for tasks and projects.
- Set up routines with repeating tasks: every day, on specific days of the week, every month/year, etc. Flexible options for what to do when you miss a routine.
- Add progress bars to tasks with quantifiable progress (in percentage or item count).

## Cross-device sync

- Link Tasksloth to GDrive and sync your task database across several devices. The shared image is stored as a plain JSON file.
- Toggleable autosync.

## Hub page

Don't know what to do? Head to the **"Today"** hub page, which uses your task database to suggest what to do next. Features:
- review your drafts and turn them into tasks.
- track overdue, high priority or coming-up-soon tasks.
- track all your routines in the same place.
- pin Themes or Projects to always track them in the hub.