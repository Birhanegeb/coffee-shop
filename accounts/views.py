from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.views import LoginView
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import AdministratorCreateForm, StaffAuthenticationForm
from .permissions import dashboard_permission

User = get_user_model()


class DashboardLoginView(LoginView):
    template_name = 'accounts/login.html'
    authentication_form = StaffAuthenticationForm
    redirect_authenticated_user = True


@dashboard_permission('auth.view_user')
def user_list(request):
    users = User.objects.order_by('-is_superuser', 'username')
    return render(request, 'dashboard/users.html', {'users': users, 'nav': 'users'})


@dashboard_permission('auth.add_user')
def user_create(request):
    form = AdministratorCreateForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = form.save()
        messages.success(request, f'Administrator "{user.username}" created.')
        return redirect('accounts:users')
    return render(request, 'dashboard/user_form.html', {'form': form, 'nav': 'users'})


@require_POST
@dashboard_permission('auth.change_user')
def user_toggle_active(request, pk):
    target = get_object_or_404(User, pk=pk)
    if target.pk == request.user.pk:
        messages.error(request, 'You cannot deactivate your own account.')
    elif target.is_superuser and not request.user.is_superuser:
        raise PermissionDenied  # only a superuser may touch a superuser
    else:
        target.is_active = not target.is_active
        target.save(update_fields=['is_active'])
        messages.success(request, f'"{target.username}" is now {"active" if target.is_active else "deactivated"}.')
    return redirect('accounts:users')
