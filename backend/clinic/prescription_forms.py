"""Clinic-defined fields. No unconfirmed clinical ranges are supplied."""
import uuid
from django import forms
from django.forms import formset_factory,BaseFormSet

KINDS=[('text','Short text'),('phone','Philippine mobile number'),('long_text','Long text'),('decimal','Decimal number'),('integer','Whole number'),('date','Date'),('choice','Dropdown')]

class TemplateForm(forms.Form):
    name=forms.CharField(max_length=100,label='Form name')
    confirmed=forms.BooleanField(label='I confirm these fields match the clinic prescription form and are appropriate to share with the customer and authorized staff.')

class RuleForm(forms.Form):
    key=forms.RegexField(r'^[a-z][a-z0-9_]{0,49}$',required=False,widget=forms.HiddenInput)
    label=forms.CharField(max_length=80,label='Field label')
    kind=forms.ChoiceField(choices=[('','Select an input type')]+KINDS,label='Input type')
    required=forms.BooleanField(required=False,label='Required before finalizing')
    minimum=forms.DecimalField(required=False,max_digits=12,decimal_places=4,label='Minimum (optional)')
    maximum=forms.DecimalField(required=False,max_digits=12,decimal_places=4,label='Maximum (optional)')
    precision=forms.IntegerField(required=False,min_value=0,max_value=4,initial=2,label='Decimal places (0–4)')
    options=forms.CharField(required=False,max_length=2000,label='Dropdown options (one per line)',widget=forms.Textarea(attrs={'rows':3}))
    def clean(self):
        data=super().clean()
        if not data.get('label'): return data
        if data.get('minimum') is not None and data.get('maximum') is not None and data['minimum']>data['maximum']:
            self.add_error('maximum','Maximum must meet or exceed minimum.')
        if data.get('kind')=='integer':
            for key in ['minimum','maximum']:
                if data.get(key) is not None and data[key] != data[key].to_integral_value(): self.add_error(key,'Use a whole-number limit.')
        if data.get('kind')=='choice':
            options=[x.strip() for x in data.get('options','').splitlines() if x.strip()]
            if not options or len(options)>20 or len(options)!=len(set(options)) or any(len(x)>100 for x in options):
                self.add_error('options','Provide 1–20 unique options, each up to 100 characters.')
        return data
    def rule(self):
        data=self.cleaned_data
        return {'key':data.get('key') or 'field_'+uuid.uuid4().hex[:16],'label':data['label'],'kind':data['kind'],'required':data['required'],'minimum':str(data['minimum']) if data.get('minimum') is not None else None,'maximum':str(data['maximum']) if data.get('maximum') is not None else None,'precision':data.get('precision') if data.get('precision') is not None else 2,'choices':[x.strip() for x in data.get('options','').splitlines() if x.strip()] if data['kind']=='choice' else []}

class RuleSet(BaseFormSet):
    def clean(self):
        super().clean()
        if any(self.errors): return
        rules=[form.cleaned_data for form in self.forms if form.cleaned_data and not form.cleaned_data.get('DELETE')]
        labels=[x['label'].casefold() for x in rules]
        keys=[x['key'] for x in rules if x.get('key')]
        if len(labels)!=len(set(labels)) or len(keys)!=len(set(keys)):
            raise forms.ValidationError('Use unique field labels and identifiers.')

RuleFormSet=formset_factory(RuleForm,formset=RuleSet,extra=1,min_num=1,max_num=50,validate_min=True,validate_max=True,can_delete=True,absolute_max=60)

def input_field(rule,required=False):
    options={'label':rule['label'],'required':required and rule['required']}
    kind=rule['kind']
    if kind in ['integer','decimal']:
        from decimal import Decimal
        for source,dest in [('minimum','min_value'),('maximum','max_value')]:
            if rule.get(source) is not None: options[dest]=Decimal(rule[source])
        if kind=='integer': return forms.IntegerField(**options)
        return forms.DecimalField(max_digits=12,decimal_places=rule.get('precision',2),**options)
    if kind=='phone':
        from .validation import phone_validator
        return forms.CharField(max_length=11,min_length=11,strip=False,validators=[phone_validator],widget=forms.TextInput(attrs={'type':'tel','inputmode':'numeric','pattern':'09[0-9]{9}','maxlength':11}),**options)
    if kind=='date': return forms.DateField(widget=forms.DateInput(attrs={'type':'date'}),**options)
    if kind=='choice': return forms.ChoiceField(choices=[('','Select an option')]+[(x,x) for x in rule['choices']],**options)
    return forms.CharField(max_length=2000 if kind=='long_text' else 300,widget=forms.Textarea(attrs={'rows':3}) if kind=='long_text' else forms.TextInput,**options)

class PrescriptionForm(forms.Form):
    revision=forms.IntegerField(min_value=0,widget=forms.HiddenInput)
    template_id=forms.IntegerField(min_value=1,widget=forms.HiddenInput)
    def __init__(self,*args,template,**kwargs):
        super().__init__(*args,**kwargs)
        self.initial['template_id']=template.pk
        for rule in template.fields: self.fields[rule['key']]=input_field(rule)
